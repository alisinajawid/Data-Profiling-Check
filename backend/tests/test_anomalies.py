"""Phase 6: possible numeric anomalies (IQR baseline and optional Isolation Forest)."""

import csv
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import AnalysisConfig, AnalysisReport
from app.schemas.anomalies import ANOMALY_NOTE, AnomalyResult
from app.services.anomalies import run_anomaly_detection
from app.services.profiling import profile_dataset
from tests.conftest import make_settings

EVALUATION = Path(__file__).resolve().parents[2] / "evaluation"
NORMAL = [str(v) for v in (98, 101, 99, 103, 97, 100, 102, 96, 104, 100, 99, 101)]


def detect(data: dict[str, list], anomaly: dict | None = None, **config) -> list[AnomalyResult]:
    frame = pd.DataFrame(data, dtype="object")
    cfg = AnalysisConfig.model_validate({"anomaly": anomaly or {}, **config})
    return run_anomaly_detection(frame, cfg, profile_dataset(frame))


def by_method(results: list[AnomalyResult], method: str) -> AnomalyResult:
    return next(result for result in results if result.method == method)


# ----------------------------------------------------------------- 6.1 IQR


def test_iqr_flags_values_outside_the_fences() -> None:
    iqr = by_method(detect({"m": NORMAL + ["250", "-40"]}), "iqr")
    assert iqr.columns_checked == ["m"]
    assert [flag.value for flag in iqr.flags] == [250, -40]
    high, low = iqr.flags
    assert "above the upper fence" in high.reason and high.value > high.upper_bound
    assert "below the lower fence" in low.reason and low.value < low.lower_bound
    fence = iqr.parameters["fences"]["m"]
    assert fence["upper"] == pytest.approx(fence["q3"] + 1.5 * fence["iqr"])


def test_values_inside_the_fences_are_not_flagged() -> None:
    assert by_method(detect({"m": NORMAL}), "iqr").flag_count == 0


def test_multiplier_changes_sensitivity() -> None:
    values = NORMAL + ["108"]  # outside 1.5 x IQR (106.5), inside 3 x IQR (111)
    assert by_method(detect({"m": values}), "iqr").flag_count == 1
    assert by_method(detect({"m": values}, {"iqr_multiplier": 3}), "iqr").flag_count == 0


def test_zero_iqr_column_is_skipped_not_flagged() -> None:
    values = ["5"] * 10 + ["6", "7"]  # Q1 = Q3 = 5
    iqr = by_method(detect({"m": values}), "iqr")
    assert iqr.flag_count == 0
    assert "IQR = 0" in iqr.parameters["skipped_columns"]["m"]


def test_too_few_values_are_skipped() -> None:
    iqr = by_method(detect({"m": ["1", "2", "100"]}), "iqr")
    assert iqr.columns_checked == []
    assert "fewer than" in iqr.parameters["skipped_columns"]["m"]


def test_only_numeric_columns_are_scanned_by_default() -> None:
    data = {
        "id": [str(1000 + i) for i in range(12)],  # numeric identifier: never scanned
        "customer_id": [str(i) for i in range(12)],
        "kind": ["a", "b"] * 6,
        "m": NORMAL,
    }
    assert by_method(detect(data), "iqr").columns_checked == ["m"]


def test_requested_columns_that_cannot_be_scanned_are_explained() -> None:
    iqr = by_method(
        detect({"kind": ["a", "b"] * 6, "m": NORMAL}, {"columns": ["m", "kind", "nope"]}), "iqr"
    )
    assert iqr.columns_checked == ["m"]
    assert iqr.parameters["skipped_columns"] == {
        "kind": "not a numeric column (profiled as categorical)",
        "nope": "not in the file",
    }


def test_missing_and_non_numeric_values_are_ignored() -> None:
    values = NORMAL * 3 + ["abc", None, "", "300"]  # still profiled as numeric
    iqr = by_method(detect({"m": values}), "iqr")
    assert [flag.value for flag in iqr.flags] == [300]


def test_flags_carry_row_and_record_id() -> None:
    codes = [f"C{i:02d}" for i in range(13)]
    iqr = by_method(detect({"code": codes, "m": NORMAL + ["900"]}), "iqr")
    flag = iqr.flags[0]
    assert (flag.row_number, flag.record_id, flag.column) == (13, "C12", "m")


# ----------------------------------------------------------------- 6.2 Isolation Forest


def test_isolation_forest_is_off_by_default() -> None:
    assert [result.method for result in detect({"m": NORMAL})] == ["iqr"]


def test_isolation_forest_flags_extreme_values_with_scores() -> None:
    values = NORMAL * 2 + ["400"]
    forest = by_method(detect({"m": values}, {"use_isolation_forest": True}), "isolation_forest")
    assert 400 in [flag.value for flag in forest.flags]
    assert all(flag.score is not None and flag.lower_bound is None for flag in forest.flags)
    assert forest.parameters["random_state"] == 42


def test_isolation_forest_is_reproducible() -> None:
    values = [str(100 + (i * 7) % 13) for i in range(40)] + ["400", "-50"]
    settings = {"use_isolation_forest": True}
    first = by_method(detect({"m": values}, settings), "isolation_forest")
    second = by_method(detect({"m": values}, settings), "isolation_forest")
    assert first == second


def test_isolation_forest_needs_enough_values() -> None:
    forest = by_method(
        detect({"m": ["1", "2", "3", "4", "5", "90"]}, {"use_isolation_forest": True}),
        "isolation_forest",
    )
    assert "fewer than 10" in forest.parameters["skipped_columns"]["m"]


# ----------------------------------------------------------------- 6.3–6.5 report


def test_every_result_says_it_is_for_review() -> None:
    for result in detect({"m": NORMAL}, {"use_isolation_forest": True}):
        assert result.note == ANOMALY_NOTE
        assert "not necessarily an error" in result.note


def test_flags_are_capped_but_counted() -> None:
    frame = pd.DataFrame({"m": NORMAL * 5 + [str(1000 + i) for i in range(10)]}, dtype="object")
    results = run_anomaly_detection(frame, AnalysisConfig(), profile_dataset(frame), max_flags=4)
    iqr = by_method(results, "iqr")
    assert (iqr.flag_count, len(iqr.flags), iqr.flags_truncated) == (10, 4, True)


# ----------------------------------------------------------------- against the ground truth


@pytest.fixture
def client(tmp_path: Path):
    with TestClient(create_app(make_settings(upload_tmp_dir=tmp_path))) as test_client:
        yield test_client


def analyse(client: TestClient, fixture: str, config: str | None = None) -> AnalysisReport:
    data = {"config": config} if config else {}
    with (EVALUATION / "fixtures" / fixture).open("rb") as handle:
        response = client.post("/api/analyses", files={"file": (fixture, handle)}, data=data)
    assert response.status_code == 201, response.text
    return AnalysisReport.model_validate(response.json())


def injected() -> set[str]:
    with (EVALUATION / "ground_truth" / "ground_truth.csv").open(encoding="utf-8") as handle:
        return {
            row["record_id"]
            for row in csv.DictReader(handle)
            if row["fixture_name"] == "numeric_anomalies"
        }


@pytest.mark.parametrize("method", ["iqr", "isolation_forest"])
def test_injected_anomalies_found_by_each_method(client, method: str) -> None:
    report = analyse(client, "numeric_anomalies.csv", '{"anomaly": {"use_isolation_forest": true}}')
    flagged = {flag.record_id for flag in by_method(report.anomalies, method).flags}
    expected = injected()
    assert expected == {"M013", "M027", "M041"}

    true_positives = len(flagged & expected)
    precision = true_positives / len(flagged)
    recall = true_positives / len(expected)
    assert (precision, recall) == (1.0, 1.0)


def test_anomalies_stay_separate_from_rule_violations(client) -> None:
    report = analyse(client, "numeric_anomalies.csv")
    assert report.summary.quality_issue_count == 0  # unusual is not a rule violation
    assert report.summary.anomaly_flag_count == 3
    assert all(check.status != "failed" for check in report.quality_checks)


def test_out_of_range_value_is_both_a_violation_and_an_anomaly(client) -> None:
    config = (EVALUATION / "configs" / "quality_records.json").read_text(encoding="utf-8")
    report = analyse(client, "quality_records.csv", config)
    iqr_flags = {(f.record_id, f.column) for f in by_method(report.anomalies, "iqr").flags}
    assert ("R020", "quantity") in iqr_flags  # unusual …
    range_check = next(c for c in report.quality_checks if c.check_id == "validity.range")
    assert range_check.evidence[0].record_id == "R020"  # … and breaks the stated rule
    assert report.summary.quality_issue_count == 5  # anomalies are not added to this
