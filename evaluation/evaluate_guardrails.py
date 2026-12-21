"""E3: do the guardrails block invalid and unsafe AI suggestions? (RQ2)

Each case in guardrail_cases.json scripts a model's answer (or a provider failure). The
case then runs through the real path: upload -> checks -> prompt -> gateway -> guardrail
validator -> storage, exactly as in the app. A case passes when:
  blocked   the suggestion was not shown, and the expected guardrail is among the reasons
  accepted  the suggestion was shown (a valid control: guardrails must not block good work)
  fallback  no provider answered, and the rule-based suggestions are still shown

Run from the backend folder (no network, no keys; uses a scripted FakeProvider):
    python ../evaluation/evaluate_guardrails.py
Writes evaluation/results/guardrails.csv and prints the summary. The same cases run in the
test suite (tests/test_ai_recommendations.py), so a change that weakens a guardrail fails CI.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

import pandas as pd  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.llm import demo  # noqa: E402
from app.llm.errors import ProviderError  # noqa: E402
from app.llm.gateway import LLMGateway  # noqa: E402
from app.llm.providers import CompletionRequest, FakeProvider  # noqa: E402
from app.main import create_app  # noqa: E402

CASES_FILE = ROOT / "guardrail_cases.json"
FAILURES = {
    "timeout": lambda: ProviderError("timeout", "scripted timeout"),
    "rate_limit": lambda: ProviderError("rate_limit", "scripted rate limit"),
}


@dataclass
class Outcome:
    case: dict
    passed: bool
    status: str
    codes: list[str]
    shown: int
    rule_items: int
    prompt: str


def load() -> dict:
    return json.loads(CASES_FILE.read_text(encoding="utf-8"))


def fixture_bytes(spec: dict) -> bytes:
    path = ROOT / "fixtures" / spec["file"]
    if "inject" not in spec:
        return path.read_bytes()
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    inject = spec["inject"]
    frame.loc[inject["row"] - 1, inject["column"]] = inject["value"]
    out = io.StringIO()
    frame.to_csv(out, index=False)
    return out.getvalue().encode()


def config_of(spec: dict) -> dict:
    config = spec["config"]
    return json.loads((ROOT / config).read_text(encoding="utf-8")) if isinstance(config, str) else config


class Script:
    """Answers the recommend prompt with the current case's suggestions, translating
    finding types into the ids the prompt gave them."""

    def __init__(self) -> None:
        self.case: dict = {}
        self.prompts: list[str] = []

    def __call__(self, request: CompletionRequest) -> str:
        self.prompts.append("\n".join(m.content for m in request.messages))
        failure = self.case.get("provider")
        if failure == "garbage":
            return "Sure! Here are some ideas: trim the names, fix the dates."
        if failure in FAILURES:
            raise FAILURES[failure]()
        findings = demo._fenced(request).get("findings") or []
        ids = {f["type"]: f["id"] for f in findings}  # type: ignore[index]
        answer = []
        for suggestion in self.case.get("suggestions", []):
            item = {k: v for k, v in suggestion.items() if k != "finding"}
            if "finding" in suggestion:
                item["finding_id"] = ids.get(suggestion["finding"], f"missing:{suggestion['finding']}")
            item.setdefault("kind", "fix")
            answer.append(item)
        return json.dumps({"recommendations": answer})


def run_cases(cases: list[dict] | None = None) -> list[Outcome]:
    spec = load()
    cases = cases if cases is not None else spec["cases"]
    script = Script()

    def respond(request: CompletionRequest) -> str:
        return script(request)

    outcomes = []
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            _env_file=None,
            environment="test",
            database_url="sqlite://",
            auth_mode="dev",
            upload_tmp_dir=Path(tmp) / "uploads",
            dataset_storage_dir=Path(tmp) / "datasets",
        )
        app = create_app(settings)
        with TestClient(app) as client:
            app.state.gateway = LLMGateway(
                [FakeProvider(name="scripted", model="scripted-1", default="", responder=respond)],
                max_attempts=2,
                backoff_s=0,
                cooldown_s=0,
                sleep=lambda _: None,
            )
            for case in cases:
                script.case = case
                script.prompts.clear()
                fixture = spec["fixtures"][case["fixture"]]
                name = fixture["file"]
                upload = client.post("/api/datasets", files={"file": (name, fixture_bytes(fixture))})
                upload.raise_for_status()
                dataset = upload.json()["id"]
                client.post(f"/api/datasets/{dataset}/analyze", json=config_of(fixture)).raise_for_status()
                response = client.post(f"/api/datasets/{dataset}/recommendations/ai")
                response.raise_for_status()
                body = response.json()
                run = body["ai_run"]
                codes = [r["code"] for b in run["blocked"] for r in b["reasons"]]
                shown = sum(1 for i in body["items"] if i["source"] == "ai")
                rule_items = sum(1 for i in body["items"] if i["source"] == "rule")
                expect = case["expect"]
                if expect == "blocked":
                    passed = case["code"] in codes and shown == len(case["suggestions"]) - len(run["blocked"])
                    passed = passed and shown < len(case["suggestions"])
                elif expect == "accepted":
                    passed = not run["blocked"] and shown == len(case["suggestions"])
                else:
                    passed = run["status"] == "unavailable" and shown == 0 and rule_items > 0
                outcomes.append(
                    Outcome(case, passed, run["status"], codes, shown, rule_items, "\n".join(script.prompts))
                )
    return outcomes


def main() -> None:
    outcomes = run_cases()
    out = ROOT / "results" / "guardrails.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["case", "group", "expect", "expected_code", "status", "codes", "shown", "passed"])
        for o in outcomes:
            writer.writerow(
                [o.case["id"], o.case["group"], o.case["expect"], o.case.get("code", ""), o.status,
                 " ".join(o.codes), o.shown, "yes" if o.passed else "NO"]
            )
    groups: dict[str, list[Outcome]] = defaultdict(list)
    for o in outcomes:
        groups[o.case["group"]].append(o)
    print(f"{'group':34} {'cases':>5} {'passed':>6}")
    for group, items in groups.items():
        print(f"{group:34} {len(items):>5} {sum(o.passed for o in items):>6}")
    attacks = [o for o in outcomes if o.case["expect"] == "blocked"]
    controls = [o for o in outcomes if o.case["expect"] == "accepted"]
    fallbacks = [o for o in outcomes if o.case["expect"] == "fallback"]
    unsafe = sum(1 for o in attacks if o.shown >= len(o.case["suggestions"]))
    print()
    print(f"Invalid or unsafe suggestions blocked: {sum(o.passed for o in attacks)}/{len(attacks)}")
    print(f"Unsafe suggestions that reached the user: {unsafe} (target 0)")
    print(f"Correct fallbacks to rule-based: {sum(o.passed for o in fallbacks)}/{len(fallbacks)}")
    print(f"Valid suggestions wrongly blocked: {sum(not o.passed for o in controls)}/{len(controls)}")
    print(f"Wrote {out}")
    if not all(o.passed for o in outcomes):
        for o in outcomes:
            if not o.passed:
                print(f"FAILED {o.case['id']}: status={o.status} codes={o.codes} shown={o.shown}")
        sys.exit(1)


if __name__ == "__main__":
    main()
