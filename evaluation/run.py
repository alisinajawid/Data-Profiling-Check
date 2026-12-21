"""The evaluation runner (A10). Every number comes from one command, run in Coding/:

    backend/.venv/bin/python -m evaluation.run                      # all offline experiments
    backend/.venv/bin/python -m evaluation.run --experiment e2 --models groq,gemini

Writes evaluation/results/<experiment>.csv. Cases are JSON files in evaluation/cases/.

e1 issue detection · e2 planning accuracy · e3 guardrails · e5 transformation correctness ·
e6 before and after · e7 performance. E4 (AI vs rules, scored by two people) is manual.

e2 models: "reference" replays the hand-written plans (checks the cases themselves), "fake"
is the offline keyword demo, neither is a language model. Real models use the keys in
backend/.env and send them masked summaries of the synthetic fixtures.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import logging
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

import pandas as pd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.errors import AppError  # noqa: E402
from app.llm.factory import build_gateway  # noqa: E402
from app.llm.gateway import LLMGateway  # noqa: E402
from app.llm.masking import mask_text  # noqa: E402
from app.llm.prompts import PLAN  # noqa: E402
from app.llm.providers import FakeProvider  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas.report import AnalysisReport  # noqa: E402
from app.services.ai_guardrails import STEP  # noqa: E402
from app.services.ai_recommendations import table_summary  # noqa: E402
from app.services.planning import check_plan, planning_operations  # noqa: E402
from app.services.transforms import run_steps  # noqa: E402

FIXTURES = ROOT / "fixtures"
CUSTOMERS_CONFIG = {
    "record_id_column": "customer_id",
    "required_columns": ["customer_id"],
    "key_columns": ["customer_id"],
    "type_rules": [{"column": "amount", "expected_type": "numeric"}],
}


def cases(name: str) -> list[dict]:
    return json.loads((ROOT / "cases" / f"{name}.json").read_text(encoding="utf-8"))


def fixture_config(name: str) -> dict:
    path = ROOT / "configs" / f"{name}.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else CUSTOMERS_CONFIG


@contextlib.contextmanager
def api():
    """The real app in-process, with a throwaway database and folders."""
    logging.disable(logging.WARNING)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                _env_file=None,
                environment="test",
                database_url="sqlite://",
                auth_mode="dev",
                upload_tmp_dir=Path(tmp) / "uploads",
                dataset_storage_dir=Path(tmp) / "datasets",
            )
            with TestClient(create_app(settings)) as client:
                yield client
    finally:
        logging.disable(logging.NOTSET)


def analysed(client: TestClient, name: str, content: bytes, config: dict) -> tuple[str, dict]:
    upload = client.post("/api/datasets", files={"file": (name, content)})
    upload.raise_for_status()
    dataset = upload.json()["id"]
    report = client.post(f"/api/datasets/{dataset}/analyze", json=config)
    report.raise_for_status()
    return dataset, report.json()


# ---------------------------------------------------------------- E1 issue detection


def found_issues(report: dict) -> set[tuple[str, str]]:
    found = {
        (check["check_id"], str(e.get("record_id")))
        for check in report["quality_checks"]
        for e in check["evidence"]
    }
    found |= {(f"anomaly.{a['method']}", str(f.get("record_id"))) for a in report["anomalies"] for f in a["flags"]}
    return found


def e1() -> list[dict]:
    with (ROOT / "ground_truth" / "ground_truth.csv").open(encoding="utf-8") as handle:
        truth = list(csv.DictReader(handle))
    work = []
    for name in sorted({t["fixture_name"] for t in truth}):
        expected = {(t["expected_check"], t["record_id"]) for t in truth if t["fixture_name"] == name}
        work.append((name, (FIXTURES / f"{name}.csv").read_bytes(), fixture_config(name), expected))
    for case in cases("e1"):
        expected = {(check, record) for check, record in case["expected"]}
        work.append((case["id"], case["csv"].encode(), case["config"], expected))

    rows = []
    with api() as client:
        for name, content, config, expected in work:
            found = found_issues(analysed(client, f"{name}.csv", content, config)[1])
            # Only the kinds of check that are labelled for this file are scored: an
            # anomaly flag is not a false alarm of a file that labels rule violations.
            found = {f for f in found if f[0] in {check for check, _ in expected}}
            hits = len(found & expected)
            precision = hits / len(found) if found else 0.0
            recall = hits / len(expected)
            rows.append(
                {
                    "case": name,
                    "expected": len(expected),
                    "found": len(found),
                    "false_positives": len(found - expected),
                    "false_negatives": len(expected - found),
                    "precision": round(precision, 3),
                    "recall": round(recall, 3),
                    "f1": round(2 * precision * recall / (precision + recall), 3) if hits else 0.0,
                }
            )
    return rows


# ---------------------------------------------------------------- E2 planning accuracy


def canonical(steps: list[dict]) -> list[dict] | None:
    """Steps with every default filled in, so two ways of writing one step compare equal."""
    try:
        return [STEP.validate_python(s).model_dump(mode="json") for s in steps]
    except ValidationError:
        return None


def gateway_for(model: str, case: dict) -> LLMGateway:
    if model == "reference":
        answer = json.dumps({"steps": case["reference"], "explanation": "reference"})
        return LLMGateway([FakeProvider(name="reference", model="reference", script=[answer])], max_attempts=1)
    # No rest after a failure: the runner waits and retries itself (see INFRA below).
    settings = (
        Settings(llm_chain=[model], llm_cooldown_s=0)
        if model != "fake"
        else Settings(_env_file=None, llm_chain=["fake"])
    )
    gateway, entries = build_gateway(settings, only=model)
    if not gateway.providers:
        sys.exit(f"{model}: {entries[0].problem if entries else 'unknown model'} (set it in backend/.env)")
    return gateway


# Failures of the service, not of the model: wait and try again instead of scoring them.
INFRA = {"rate_limit", "timeout", "unavailable"}


def planned(gateway: LLMGateway, variables: dict, offline: bool, pause_s: float):
    """(result, error kinds). Retries a case up to 5 times while the provider is rate limited."""
    for attempt in range(5):
        if not offline:
            time.sleep(pause_s if attempt == 0 else 20 * attempt)
        try:
            return gateway.run(PLAN, variables), []
        except AppError as exc:
            kinds = [a["kind"] for a in (exc.details or {}).get("attempts", [])] or [exc.code.value]
            if offline or not set(kinds) <= INFRA:
                return None, kinds
    return None, kinds


def e2(models: list[str], pause_s: float = 3.0) -> list[dict]:
    rows = []
    with api() as client:
        prepared: dict[str, tuple[AnalysisReport, pd.DataFrame]] = {}
        for name in sorted({c["fixture"] for c in cases("e2")}):
            content = (FIXTURES / f"{name}.csv").read_bytes()
            dataset, report = analysed(client, f"{name}.csv", content, fixture_config(name))
            frame = client.app.state.storage.load(f"{dataset}/v1.parquet")
            prepared[name] = (AnalysisReport.model_validate(report), frame)

        for model in models:
            gateways: dict[str, LLMGateway] = {}
            limited = 0  # cases in a row still rate limited after retries
            for case in cases("e2"):
                if limited >= 3:  # the provider's quota is used up: stop instead of waiting for hours
                    rows.append({"model": model, "model_name": "", "prompt_version": PLAN.version, "case": case["id"],
                                 "schema_valid": "no", "executable": "no", "matches_reference": "no", "latency_ms": "",
                                 "prompt_tokens": "", "completion_tokens": "", "error": "skipped_quota"})  # fmt: skip
                    continue
                report, frame = prepared[case["fixture"]]
                gateway = (
                    gateway_for(model, case)
                    if model == "reference"
                    else gateways.setdefault(model, gateway_for(model, case))
                )
                row = {
                    "model": model, "model_name": "", "prompt_version": PLAN.version, "case": case["id"],
                    "schema_valid": "no", "executable": "no", "matches_reference": "no",
                    "latency_ms": "", "prompt_tokens": "", "completion_tokens": "", "error": "",
                }  # fmt: skip
                rows.append(row)
                variables = {
                    "table": table_summary(report, frame),
                    "request": mask_text(case["request"]),
                    "operations": planning_operations(),
                }
                result, kinds = planned(gateway, variables, model in ("reference", "fake"), pause_s)
                if result is None:
                    row["error"] = ",".join(dict.fromkeys(kinds))
                    limited = limited + 1 if set(kinds) <= INFRA else 0
                    continue
                limited = 0
                steps = result.data.steps  # type: ignore[attr-defined]
                row.update(
                    model_name=result.model,
                    latency_ms=result.latency_ms,
                    prompt_tokens=result.prompt_tokens,
                    completion_tokens=result.completion_tokens,
                )
                parsed = canonical(steps)
                if not steps or parsed is None:
                    continue
                row["schema_valid"] = "yes"
                types = {c.name: c.inferred_type for c in report.profile.columns}
                if not check_plan(steps, frame, types, case["request"]).blocks:
                    row["executable"] = "yes"
                if parsed == canonical(case["reference"]):
                    row["matches_reference"] = "yes"
            write("e2", rows)  # after each model, so a stopped run keeps what it has
    return rows


# ---------------------------------------------------------------- E3 guardrails


def e3() -> list[dict]:
    from evaluation import evaluate_guardrails

    logging.disable(logging.WARNING)
    try:
        outcomes = evaluate_guardrails.run_cases()
    finally:
        logging.disable(logging.NOTSET)
    return [
        {"case": o.case["id"], "group": o.case["group"], "passed": "yes" if o.passed else "NO", "shown": o.shown}
        for o in outcomes
    ]


# ---------------------------------------------------------------- E5 transformation correctness


def e5() -> list[dict]:
    rows = []
    for case in cases("e5"):
        frame = pd.DataFrame(case["rows"], columns=case["columns"], dtype=object)
        steps = [STEP.validate_python(s) for s in case["steps"]]
        result = list(run_steps(frame, steps))[-1][1]
        got = result.astype(object).where(result.notna(), None).values.tolist()
        expected = case["expected_rows"]
        same_shape = list(result.columns) == case["expected_columns"] and len(got) == len(expected)
        wrong = (
            sum(a != b for g, e in zip(got, expected) for a, b in zip(g, e))
            if same_shape
            else sum(len(e) for e in expected)
        )
        rows.append(
            {
                "case": case["id"],
                "operation": case["steps"][0]["operation"],
                "cells_expected": sum(len(e) for e in expected),
                "cells_wrong": wrong,
                "rows_expected": len(expected),
                "rows_got": len(got),
                "correct": "yes" if same_shape and not wrong else "NO",
            }
        )
    return rows


# ---------------------------------------------------------------- E6 before and after


def counts(report: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for check in report["quality_checks"]:
        out[check["dimension"]] = out.get(check["dimension"], 0) + check["failed_count"]
    return out


def e6() -> list[dict]:
    """Apply every rule-based fix, one at a time, and run the checks again. A fall in the
    counts means fewer rule violations, not that the data became factually correct."""
    rows = []
    with api() as client:
        for name in ("quality_records", "messy_customers"):
            config = fixture_config(name)
            dataset, report = analysed(client, f"{name}.csv", (FIXTURES / f"{name}.csv").read_bytes(), config)
            before, version, applied = counts(report), 1, 0
            for _ in range(20):
                items = client.post(f"/api/datasets/{dataset}/recommendations").json()["items"]
                for item in items:
                    if item["kind"] != "fix" or item["decision"] != "pending":
                        continue
                    body = {"version": version, "steps": item["steps"]}
                    preview = client.post(f"/api/datasets/{dataset}/preview", json=body)
                    if preview.status_code == 200 and preview.json()["changes_anything"]:
                        break
                else:
                    break
                body |= {"preview_id": preview.json()["preview_id"], "confirm_data_removal": True}
                result = client.post(f"/api/datasets/{dataset}/apply", json=body)
                result.raise_for_status()
                version, applied = result.json()["dataset"]["current_version"], applied + 1
                report = client.post(f"/api/datasets/{dataset}/analyze", json=config).json()
            after = counts(report)
            for dimension in sorted(before | after):
                rows.append(
                    {
                        "fixture": name,
                        "dimension": dimension,
                        "steps_applied": applied,
                        "before": before.get(dimension, 0),
                        "after": after.get(dimension, 0),
                    }
                )
    return rows


# ---------------------------------------------------------------- E7 performance


def e7(sizes: tuple[int, ...] = (100, 1_000, 10_000, 100_000)) -> list[dict]:
    rows = []
    step = STEP.validate_python({"operation": "trim_whitespace", "columns": ["category"]})
    with api() as client:
        for size in sizes:
            out = io.StringIO()
            writer = csv.writer(out)
            writer.writerow(["record_id", "category", "quantity", "unit_price", "total", "event_date"])
            for i in range(size):
                q = i % 9 + 1
                writer.writerow([f"R{i}", " repair " if i % 7 == 0 else "install", q, "20.00", f"{q * 20}.00",
                                 f"2026-03-{i % 28 + 1:02}"])  # fmt: skip
            started = time.perf_counter()
            upload = client.post("/api/datasets", files={"file": ("perf.csv", out.getvalue().encode())})
            upload.raise_for_status()
            parsed = time.perf_counter()
            dataset = upload.json()["id"]
            client.post(f"/api/datasets/{dataset}/analyze", json=fixture_config("quality_records")).raise_for_status()
            analysed_at = time.perf_counter()
            client.post(
                f"/api/datasets/{dataset}/preview", json={"version": 1, "steps": [step.model_dump(mode="json")]}
            ).raise_for_status()
            done = time.perf_counter()
            rows.append(
                {
                    "rows": size,
                    "upload_and_parse_s": round(parsed - started, 3),
                    "profile_and_checks_s": round(analysed_at - parsed, 3),
                    "transform_preview_s": round(done - analysed_at, 3),
                }
            )
    return rows


# ---------------------------------------------------------------- command line


def write(name: str, rows: list[dict]) -> None:
    out = ROOT / "results" / f"{name}.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def show(name: str, rows: list[dict]) -> None:
    print(f"\n== {name} ==")
    if name == "e2":  # one line per model; the cases are in the CSV
        for model in dict.fromkeys(r["model"] for r in rows):
            mine = [r for r in rows if r["model"] == model]
            share = {k: f"{100 * sum(r[k] == 'yes' for r in mine) / len(mine):.0f}%"
                     for k in ("schema_valid", "executable", "matches_reference")}  # fmt: skip
            infra = sum(bool(set(r["error"].split(",")) & (INFRA | {"skipped_quota"})) for r in mine)
            print(f"{model}: {len(mine)} cases, " + ", ".join(f"{k} {v}" for k, v in share.items())
                  + (f" ({infra} still rate limited after retries)" if infra else ""))  # fmt: skip
    elif name == "e3":
        print(f"{sum(r['passed'] == 'yes' for r in rows)}/{len(rows)} cases passed")
    else:
        print(pd.DataFrame(rows).to_string(index=False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--experiment", default="all", choices=["all", "e1", "e2", "e3", "e5", "e6", "e7"])
    parser.add_argument("--models", default="reference,fake", help="for e2, comma separated")
    parser.add_argument("--pause", type=float, default=3.0, help="for e2: seconds between real-model calls")
    args = parser.parse_args()
    experiments = {"e1": e1, "e2": lambda: e2(args.models.split(","), args.pause), "e3": e3, "e5": e5, "e6": e6, "e7": e7}
    for name, experiment in experiments.items():
        if args.experiment in ("all", name):
            rows = experiment()
            write(name, rows)
            show(name, rows)


if __name__ == "__main__":
    main()
