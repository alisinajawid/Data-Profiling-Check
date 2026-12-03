"""Phase 5: rule-based quality checks with evidence."""

import csv
import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import AnalysisConfig, AnalysisReport
from app.schemas.quality import CheckResult
from app.services.analysis import summarize
from app.services.profiling import profile_dataset
from app.services.quality import run_quality_checks
from tests.conftest import make_settings

EVALUATION = Path(__file__).resolve().parents[2] / "evaluation"


def run(data: dict[str, list], config: dict | None = None, max_evidence: int = 100):
    frame = pd.DataFrame(data, dtype="object")
    cfg = AnalysisConfig.model_validate(config or {"check_duplicate_rows": False})
    return run_quality_checks(frame, cfg, profile_dataset(frame), max_evidence)


def only(results: list[CheckResult], check_id: str, column: str | None = "any") -> CheckResult:
    found = [r for r in results if r.check_id == check_id and (column == "any" or r.column == column)]
    assert len(found) == 1, [r.check_id for r in results]
    return found[0]


# ----------------------------------------------------------------- 5.1 completeness


def test_required_column_reports_blank_rows() -> None:
    results = run(
        {"id": ["A", "B", "C", "D"], "name": ["x", None, "  ", "y"]},
        {"record_id_column": "id", "required_columns": ["name"], "check_duplicate_rows": False},
    )
    check = only(results, "completeness.required")
    assert (check.status, check.evaluated_count, check.failed_count) == ("failed", 4, 2)
    assert [(e.row_number, e.record_id) for e in check.evidence] == [(2, "B"), (3, "C")]


def test_missing_values_in_optional_columns_are_not_violations() -> None:
    results = run({"name": ["x", None]})
    assert not [r for r in results if r.check_id.startswith("completeness")]


def test_unknown_column_is_skipped_with_reason() -> None:
    results = run({"a": ["1"]}, {"required_columns": ["nope"], "check_duplicate_rows": False})
    check = only(results, "completeness.required")
    assert check.status == "skipped"
    assert "not in the file" in check.message


# ----------------------------------------------------------------- 5.2 uniqueness


def test_key_duplicates_point_to_first_occurrence() -> None:
    results = run(
        {"id": ["A", "B", "A", " A ", None, None]},
        {"key_columns": ["id"], "check_duplicate_rows": False},
    )
    check = only(results, "uniqueness.key")
    assert check.failed_count == 2  # rows 3 and 4 repeat row 1; blanks are not compared
    assert check.evaluated_count == 4
    assert [e.reason for e in check.evidence] == ["duplicate of row 1", "duplicate of row 1"]


def test_duplicate_rows() -> None:
    results = run(
        {"a": ["1", "2", "1", None, None], "b": ["x", "y", "x ", None, None]},
        {"check_duplicate_rows": True},
    )
    check = only(results, "uniqueness.duplicate_rows")
    assert check.failed_count == 1  # row 3 = row 1 after trimming; empty rows ignored
    assert check.evidence[0].row_number == 3
    assert check.evidence[0].reason == "identical to row 1"
    assert check.column is None


# ----------------------------------------------------------------- 5.3 validity


def test_range_rule() -> None:
    results = run(
        {"q": ["5", "-1", "1001", "abc", "1000"]},
        {"range_rules": [{"column": "q", "min": 0, "max": 1000}], "check_duplicate_rows": False},
    )
    check = only(results, "validity.range")
    assert check.failed_count == 2
    assert [e.reason for e in check.evidence] == [
        "-1 is less than the minimum 0",
        "1001 is greater than the maximum 1000",
    ]
    assert "not numbers" in check.message  # "abc" is reported by the type check instead


def test_one_sided_range() -> None:
    results = run(
        {"q": ["5", "-1"]},
        {"range_rules": [{"column": "q", "min": 0}], "check_duplicate_rows": False},
    )
    check = only(results, "validity.range")
    assert check.rule == "q must be at least 0"
    assert check.failed_count == 1


def test_explicit_type_rule() -> None:
    results = run(
        {"price": ["1.5", "2", "free", "3"]},
        {"type_rules": [{"column": "price", "expected_type": "numeric"}], "check_duplicate_rows": False},
    )
    check = only(results, "validity.type", "price")
    assert check.failed_count == 1
    assert check.evidence[0].value == "free"
    assert "inferred" not in check.rule  # it is the user's rule


def test_automatic_type_check_from_the_profile() -> None:
    values = [str(i) for i in range(1, 40)] + ["abc"]  # still profiled as numeric
    check = only(run({"quantity": values}), "validity.type", "quantity")
    assert check.failed_count == 1
    assert check.evidence[0].row_number == 40
    assert "profiled as numeric" in check.rule


def test_automatic_date_check() -> None:
    values = [f"2026-03-{d:02d}" for d in range(1, 28)] + ["2026-13-45"]
    check = only(run({"when": values}), "validity.type", "when")
    assert check.failed_count == 1
    assert "YYYY-MM-DD" in check.evidence[0].reason


def test_explicit_rule_replaces_the_automatic_check() -> None:
    values = [f"2026-03-{d:02d}" for d in range(1, 28)] + ["2026-13-45"]
    results = run(
        {"when": values},
        {"date_rules": [{"column": "when", "format": "%Y-%m-%d"}], "check_duplicate_rows": False},
    )
    assert only(results, "validity.date").failed_count == 1
    assert not [r for r in results if r.check_id == "validity.type"]  # no double report


def test_date_rule_without_format_accepts_common_formats() -> None:
    results = run(
        {"d": ["2026-03-01", "01.03.2026", "soon"]},
        {"date_rules": [{"column": "d"}], "check_duplicate_rows": False},
    )
    assert only(results, "validity.date").failed_count == 1


def test_type_rule_for_text_is_skipped() -> None:
    results = run(
        {"t": ["a", "b"]},
        {"type_rules": [{"column": "t", "expected_type": "text"}], "check_duplicate_rows": False},
    )
    assert only(results, "validity.type").status == "skipped"


# ----------------------------------------------------------------- 5.4 consistency


PRODUCT = {"name": "line total", "total_column": "total", "factor_columns": ["q", "p"], "tolerance": 0.01}


def test_product_rule() -> None:
    results = run(
        {"q": ["3", "2", "0.1", "1", None], "p": ["25", "10", "3", "x", "5"], "total": ["75", "21", "0.3", "1", "5"]},
        {"consistency_rules": [PRODUCT], "check_duplicate_rows": False},
    )
    check = only(results, "consistency.product")
    assert check.evaluated_count == 3  # the rows with "x" and the blank cannot be checked
    assert check.failed_count == 1  # 0.1 × 3 = 0.30000000000000004 is fine
    assert check.evidence[0].reason == "expected 2 × 10 = 20, found 21 (difference 1)"
    assert "2 row(s) were not checked" in check.message


def test_product_rule_with_missing_column_is_skipped() -> None:
    results = run({"q": ["1"]}, {"consistency_rules": [PRODUCT], "check_duplicate_rows": False})
    check = only(results, "consistency.product")
    assert check.status == "skipped"
    assert "total, p" in check.message


# ----------------------------------------------------------------- 5.5 evidence and 5.6 summary


def test_evidence_is_capped_but_counted() -> None:
    values = [str(i) for i in range(200)]
    results = run(
        {"q": values},
        {"range_rules": [{"column": "q", "max": 9}], "check_duplicate_rows": False},
        max_evidence=10,
    )
    check = only(results, "validity.range")
    assert check.failed_count == 190
    assert len(check.evidence) == 10
    assert check.evidence_truncated is True


def test_summary_counts_and_no_score() -> None:
    results = run(
        {"id": ["A", "A"], "n": ["1", "2"]},
        {"key_columns": ["id"], "required_columns": ["missing_col"]},
    )
    summary = summarize(results)
    assert (summary.checks_failed, summary.checks_skipped) == (1, 1)
    assert summary.quality_issue_count == 1
    assert not any("score" in field for field in summary.model_dump())


# ----------------------------------------------------------------- against the ground truth


@pytest.fixture
def client(tmp_path: Path):
    with TestClient(create_app(make_settings(upload_tmp_dir=tmp_path))) as test_client:
        yield test_client


def analyse(client: TestClient, fixture: str, config_name: str | None) -> AnalysisReport:
    data = {}
    if config_name:
        data["config"] = (EVALUATION / "configs" / config_name).read_text(encoding="utf-8")
    with (EVALUATION / "fixtures" / fixture).open("rb") as handle:
        response = client.post("/api/analyses", files={"file": (fixture, handle)}, data=data)
    assert response.status_code == 201, response.text
    return AnalysisReport.model_validate(response.json())


def findings(report: AnalysisReport) -> set[tuple[str | None, str, str | None]]:
    return {
        (evidence.record_id, check.check_id, check.column)
        for check in report.quality_checks
        for evidence in check.evidence
    }


def ground_truth(fixture: str) -> set[tuple[str, str, str]]:
    with (EVALUATION / "ground_truth" / "ground_truth.csv").open(encoding="utf-8") as handle:
        return {
            (row["record_id"], row["expected_check"], row["column_name"])
            for row in csv.DictReader(handle)
            if row["fixture_name"] == fixture
        }


@pytest.mark.parametrize("fixture", ["quality_records.csv", "quality_records.xlsx"])
def test_all_labelled_issues_found_and_nothing_else(client, fixture: str) -> None:
    report = analyse(client, fixture, "quality_records.json")
    expected = ground_truth("quality_records")
    assert len(expected) == 5
    assert findings(report) == expected  # no misses, no unexpected findings
    assert report.summary.quality_issue_count == 5


def test_results_are_reproducible(client) -> None:
    first = analyse(client, "quality_records.csv", "quality_records.json")
    second = analyse(client, "quality_records.csv", "quality_records.json")
    assert first.quality_checks == second.quality_checks


def test_without_rules_only_automatic_checks_run(client) -> None:
    report = analyse(client, "quality_records.csv", None)
    check_ids = {check.check_id for check in report.quality_checks}
    assert check_ids == {"uniqueness.duplicate_rows", "validity.type"}
    # The impossible date is still caught, by the automatic check on the date column.
    assert ("R025", "validity.type", "event_date") in findings(report)


def test_record_id_comes_from_the_identifier_column_when_not_configured() -> None:
    numbers = [str(i) for i in range(39)] + ["x"]  # 39 of 40 numbers: profiled as numeric
    results = run({"code": [f"C{i}" for i in range(40)], "n": numbers})
    check = only(results, "validity.type", "n")
    assert check.evidence[0].record_id == "C39"


def test_clean_anomaly_fixture_has_no_rule_violations(client) -> None:
    report = analyse(client, "numeric_anomalies.csv", None)
    assert report.summary.quality_issue_count == 0  # extreme values are Phase 6's job


def test_config_example_in_docs_still_valid() -> None:
    raw = json.loads((EVALUATION.parent / "docs" / "examples" / "analysis_config.json").read_text())
    AnalysisConfig.model_validate(raw)
