"""Phase 2.4: the documented examples must match the Pydantic schemas exactly."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.schemas import AnalysisConfig, AnalysisReport, ErrorResponse, RangeRule

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "examples"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def test_example_report_matches_schema() -> None:
    raw = load("analysis_report.json")
    report = AnalysisReport.model_validate(raw)
    # Round trip: dumping to JSON and reading back gives the same report.
    assert AnalysisReport.model_validate_json(report.model_dump_json()) == report
    assert report.summary.quality_issue_count == sum(c.failed_count for c in report.quality_checks)
    assert report.summary.anomaly_flag_count == sum(len(a.flags) for a in report.anomalies)


def test_example_config_and_error_match_schema() -> None:
    AnalysisConfig.model_validate(load("analysis_config.json"))
    ErrorResponse.model_validate(load("error_response.json"))


def test_config_defaults_are_empty_rules() -> None:
    config = AnalysisConfig()
    assert config.required_columns == []
    assert config.anomaly.iqr_multiplier == 1.5
    assert config.anomaly.use_isolation_forest is False


@pytest.mark.parametrize(
    "rule",
    [
        {"column": "quantity"},  # no bounds at all
        {"column": "quantity", "min": 10, "max": 1},  # min > max
    ],
)
def test_invalid_range_rules_are_rejected(rule: dict) -> None:
    with pytest.raises(ValidationError):
        RangeRule.model_validate(rule)


def test_row_numbers_are_one_based() -> None:
    raw = load("analysis_report.json")
    check = next(c for c in raw["quality_checks"] if c["evidence"])
    check["evidence"][0]["row_number"] = 0
    with pytest.raises(ValidationError):
        AnalysisReport.model_validate(raw)
