"""Evaluate the rule-based recommendations (A3) against the labelled fixtures.

For each fixture the report is built with its config, recommendations are generated, and
the set of (rule_id, columns) is compared with the expected set in
ground_truth/recommendations_<name>.json. A recommendation that is expected and found
is a hit; one found but not expected is a false alarm; one expected but missing is a miss.
It also checks that every "fix" can be previewed against the real data.

Run from the backend folder (so the app can be imported):
    python ../evaluation/evaluate_recommendations.py
Writes evaluation/results/recommendations.csv. This is the baseline the AI layer (A4)
must beat or match.
"""

import csv
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

CASES = [
    ("quality_records", "quality_records.csv", ROOT / "configs" / "quality_records.json"),
    (
        "messy_customers",
        "messy_customers.csv",
        {
            "record_id_column": "customer_id",
            "required_columns": ["customer_id"],
            "key_columns": ["customer_id"],
            "type_rules": [{"column": "amount", "expected_type": "numeric"}],
        },
    ),
]


def keyed(items: list[dict]) -> set[tuple[str, tuple[str, ...]]]:
    return {(i["rule_id"], tuple(sorted(i["columns"]))) for i in items}


def main() -> None:
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            _env_file=None,
            environment="test",
            database_url="sqlite://",
            upload_tmp_dir=Path(tmp) / "uploads",
            dataset_storage_dir=Path(tmp) / "datasets",
            auth_mode="dev",
        )
        with TestClient(create_app(settings)) as client:
            for name, fixture, config in CASES:
                if isinstance(config, Path):
                    config = json.loads(config.read_text(encoding="utf-8"))
                with (ROOT / "fixtures" / fixture).open("rb") as handle:
                    dataset = client.post("/api/datasets", files={"file": (fixture, handle)}).json()["id"]
                client.post(f"/api/datasets/{dataset}/analyze", json=config)
                items = client.post(f"/api/datasets/{dataset}/recommendations").json()["items"]
                found = keyed([{"rule_id": i["rule_id"], "columns": i["finding"]["columns"]} for i in items])
                truth = json.loads((ROOT / "ground_truth" / f"recommendations_{name}.json").read_text("utf-8"))
                expected = keyed(truth)
                hits = len(found & expected)
                runnable = 0
                for item in items:
                    if item["kind"] != "fix":
                        continue
                    response = client.post(
                        f"/api/datasets/{dataset}/preview", json={"version": 1, "steps": item["steps"]}
                    )
                    runnable += int(response.status_code == 200 and response.json()["changes_anything"])
                fixes = sum(1 for i in items if i["kind"] == "fix")
                results.append(
                    {
                        "fixture": name,
                        "expected": len(expected),
                        "found": len(found),
                        "hits": hits,
                        "false_alarms": len(found - expected),
                        "misses": len(expected - found),
                        "precision": round(hits / len(found), 3) if found else 1.0,
                        "recall": round(hits / len(expected), 3) if expected else 1.0,
                        "fixes": fixes,
                        "fixes_that_run": runnable,
                    }
                )
    out = ROOT / "results" / "recommendations.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
    for row in results:
        print(row)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
