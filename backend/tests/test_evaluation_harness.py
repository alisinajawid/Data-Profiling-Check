"""A10: the evaluation runner gives the same counts every time (offline)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from evaluation import run  # noqa: E402


def test_every_issue_case_is_detected() -> None:
    rows = run.e1()
    assert len(rows) >= 5
    assert all(r["false_negatives"] == 0 for r in rows), rows


def test_every_operation_has_a_correct_transformation_case() -> None:
    rows = run.e5()
    assert {r["operation"] for r in rows} >= {
        "remove_duplicates", "remove_empty_rows", "trim_whitespace", "change_case", "replace_values",
        "handle_missing", "convert_type", "standardize_dates", "map_categories", "rename_drop_columns",
    }  # fmt: skip
    assert all(r["correct"] == "yes" for r in rows), rows


def test_reference_plans_all_pass_the_guardrails() -> None:
    rows = run.e2(["reference"])
    assert len(rows) >= 30
    assert all(r["executable"] == "yes" and r["matches_reference"] == "yes" for r in rows), rows


def test_cleaning_the_fixtures_creates_no_new_problems() -> None:
    for row in run.e6():
        assert row["after"] <= row["before"], row
