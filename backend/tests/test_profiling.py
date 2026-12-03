"""Phase 4.1–4.2: row/column counts and column type inference."""

from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas import AnalysisReport
from app.schemas.common import ColumnType
from app.services.profiling import (
    infer_column_type,
    looks_like_id_name,
    missing_mask,
    profile_column,
    profile_dataset,
)
from tests.conftest import make_settings

FIXTURES = Path(__file__).resolve().parents[2] / "evaluation" / "fixtures"


def infer(values: list[str], name: str = "column") -> ColumnType:
    return infer_column_type(name, pd.Series(values, dtype="object")).column_type


# ----------------------------------------------------------------- 4.1 counts


def test_row_and_column_counts() -> None:
    frame = pd.DataFrame({"a": ["1", "2", "3"], "b": ["x", None, "z"]})
    profile = profile_dataset(frame)
    assert (profile.row_count, profile.column_count) == (3, 2)
    assert [column.name for column in profile.columns] == ["a", "b"]


def test_missing_counts_include_blank_strings() -> None:
    column = pd.Series(["a", None, "", "   ", "b"], dtype="object")
    assert missing_mask(column).tolist() == [False, True, True, True, False]
    profile = profile_column("c", column)
    assert profile.missing_count == 3
    assert profile.missing_ratio == 0.6
    assert profile.distinct_count == 2


def test_samples_are_distinct_and_capped() -> None:
    column = pd.Series(["a", "a", "b", "c", "d", "e", "f", "g"], dtype="object")
    assert profile_column("c", column).sample_values == ["a", "b", "c", "d", "e"]


# ----------------------------------------------------------------- 4.2 each type


def test_empty() -> None:
    assert profile_column("c", pd.Series([None, "", " "], dtype="object")).inferred_type == "empty"


@pytest.mark.parametrize("values", [["true", "false", "TRUE"], ["yes", "no", "No", "yes"]])
def test_boolean(values: list[str]) -> None:
    assert infer(values) == ColumnType.BOOLEAN


@pytest.mark.parametrize(
    "values",
    [
        ["1", "2", "3", "2", "1"],
        ["12.5", "-3", "1e3", "0.001", "7"],
        ["35.00", "20.00", "25.00", "20.00", "35.00"],
    ],
)
def test_numeric(values: list[str]) -> None:
    assert infer(values) == ColumnType.NUMERIC


def test_one_bad_value_keeps_the_column_numeric() -> None:
    values = [str(i) for i in range(1, 40)] + ["abc"]  # 39 of 40 = 97.5%
    decision = infer_column_type("quantity", pd.Series(values))
    assert decision.column_type == ColumnType.NUMERIC
    assert "39 of 40" in decision.reason


def test_many_bad_values_make_it_text_and_say_why() -> None:
    values = ["1", "2", "3", "4", "5", "6", "7", "x", "y", "z"]  # 70% numbers
    decision = infer_column_type("quantity", pd.Series(values))
    assert decision.column_type == ColumnType.TEXT
    assert "Mixed values" in decision.reason


@pytest.mark.parametrize(
    "values, label",
    [
        (["2026-03-01", "2026-03-02", "2026-12-31"], "YYYY-MM-DD"),
        (["01.03.2026", "15.03.2026", "31.12.2026"], "DD.MM.YYYY"),
        (["2026-03-01 00:00:00", "2026-03-02 00:00:00"], "YYYY-MM-DD hh:mm:ss"),  # from Excel
        (["03/25/2026", "12/31/2026", "01/15/2026"], "MM/DD/YYYY"),
    ],
)
def test_dates(values: list[str], label: str) -> None:
    decision = infer_column_type("when", pd.Series(values))
    assert decision.column_type == ColumnType.DATE
    assert label in decision.reason


def test_ambiguous_dates_prefer_day_first() -> None:
    decision = infer_column_type("when", pd.Series(["01/02/2026", "03/04/2026"]))
    assert "DD/MM/YYYY" in decision.reason


def test_impossible_date_does_not_change_the_type() -> None:
    values = [f"2026-03-{day:02d}" for day in range(1, 29)] + ["2026-13-45"]
    assert infer(values) == ColumnType.DATE


def test_plain_numbers_are_not_dates() -> None:
    assert infer(["20260301", "20260302", "20260303"]) == ColumnType.NUMERIC


@pytest.mark.parametrize(
    "name, values",
    [
        ("code", ["R001", "R002", "R003", "R004", "R005", "R006"]),  # unique, no spaces
        ("record_id", ["A", "B"]),  # few values, but the name says id
        ("customer_id", ["101", "102", "103", "104", "105"]),  # numeric id
        ("order", ["a8f3", "b912", "c771", "d004", "e5e5", "f010"]),
    ],
)
def test_identifier(name: str, values: list[str]) -> None:
    assert infer(values, name) == ColumnType.IDENTIFIER


def test_unique_numbers_without_id_name_stay_numeric() -> None:
    assert infer(["10.5", "11.2", "9.8", "12.1", "10.0"], "weight") == ColumnType.NUMERIC


def test_too_few_values_to_call_it_an_identifier() -> None:
    assert infer(["R1", "R2", "R3"], "code") != ColumnType.IDENTIFIER


def test_identifier_tolerates_a_duplicate() -> None:
    values = [f"R{i:03d}" for i in range(1, 51)] + ["R011"]  # 50 of 51 unique
    assert infer(values, "record_id") == ColumnType.IDENTIFIER


def test_categorical() -> None:
    values = ["repair", "install", "repair", "inspection", "install", "repair"]
    assert infer(values) == ColumnType.CATEGORICAL


def test_text() -> None:
    values = ["Leaking pipe in kitchen", "Window does not close", "New boiler", "Paint walls"]
    assert infer(values, "notes") == ColumnType.TEXT


@pytest.mark.parametrize(
    "name, expected",
    [
        ("id", True),
        ("record_id", True),
        ("Customer ID", True),
        ("customerId", True),
        ("uuid", True),
        ("idea", False),
        ("paid", False),
        ("valid_from", False),
    ],
)
def test_id_name_detection(name: str, expected: bool) -> None:
    assert looks_like_id_name(name) is expected


def test_every_column_gets_a_reason() -> None:
    frame = pd.DataFrame({"a": ["1", "2"], "b": [None, None], "c": ["x", "y"]})
    assert all(column.type_reason for column in profile_dataset(frame).columns)


# ----------------------------------------------------------------- through the API


@pytest.fixture
def client(tmp_path: Path):
    with TestClient(create_app(make_settings(upload_tmp_dir=tmp_path))) as test_client:
        yield test_client


def upload_fixture(client: TestClient, name: str) -> AnalysisReport:
    with (FIXTURES / name).open("rb") as handle:
        response = client.post("/api/analyses", files={"file": (name, handle)})
    assert response.status_code == 201, response.text
    return AnalysisReport.model_validate(response.json())


EXPECTED_TYPES = {
    "record_id": "identifier",
    "category": "categorical",
    "quantity": "numeric",
    "unit_price": "numeric",
    "total": "numeric",
    "event_date": "date",
}


@pytest.mark.parametrize("name", ["quality_records.csv", "quality_records.xlsx"])
def test_fixture_types(client, name: str) -> None:
    report = upload_fixture(client, name)
    assert report.profile.row_count == 51
    assert {c.name: c.inferred_type.value for c in report.profile.columns} == EXPECTED_TYPES
    category = next(c for c in report.profile.columns if c.name == "category")
    assert category.missing_count == 1  # the seeded blank in R007


def test_csv_and_xlsx_profiles_match(client) -> None:
    from_csv = upload_fixture(client, "quality_records.csv").profile
    from_xlsx = upload_fixture(client, "quality_records.xlsx").profile
    assert from_csv == from_xlsx


def test_anomaly_fixture_types(client) -> None:
    report = upload_fixture(client, "numeric_anomalies.csv")
    types = {c.name: c.inferred_type.value for c in report.profile.columns}
    assert types == {"record_id": "identifier", "measurement": "numeric"}


# ----------------------------------------------------------------- 4.3 statistics


def test_numeric_stats_basic() -> None:
    stats = profile_column("n", pd.Series(["1", "2", "3", "4"], dtype="object")).numeric_stats
    assert stats is not None
    assert (stats.count, stats.min, stats.max, stats.mean, stats.median) == (4, 1, 4, 2.5, 2.5)
    assert (stats.q1, stats.q3) == (1.75, 3.25)  # linear interpolation, like Excel QUARTILE.INC
    assert stats.std == pytest.approx(1.290994, abs=1e-6)  # sample std (n - 1)


def test_stats_skip_missing_and_non_numeric_values() -> None:
    values = [str(i) for i in range(1, 40)] + ["abc", None, ""]
    profile = profile_column("quantity", pd.Series(values, dtype="object"))
    assert profile.inferred_type == ColumnType.NUMERIC
    assert profile.numeric_stats.count == 39  # "abc" and the two blanks are not used
    assert profile.numeric_stats.max == 39


def test_single_value_has_no_std() -> None:
    values = ["7"] + [None] * 3
    assert profile_column("n", pd.Series(values, dtype="object")).numeric_stats.std is None


def test_stats_are_rounded() -> None:
    stats = profile_column("n", pd.Series(["0.1", "0.2"], dtype="object")).numeric_stats
    assert stats.mean == 0.15  # not 0.15000000000000002


@pytest.mark.parametrize(
    "name, values",
    [
        ("customer_id", ["101", "102", "103", "104", "105"]),  # identifier: no stats
        ("when", ["2026-03-01", "2026-03-02", "2026-03-03"]),
        ("kind", ["a", "b", "a", "b", "a", "b"]),
    ],
)
def test_only_numeric_columns_get_stats(name: str, values: list[str]) -> None:
    assert profile_column(name, pd.Series(values, dtype="object")).numeric_stats is None


# ----------------------------------------------------------------- 4.4 dataset summary


def test_dataset_summary() -> None:
    frame = pd.DataFrame(
        {"id": ["A1", "A2", "A3"], "n": ["1", None, "3"], "empty": [None, None, None]}
    )
    profile = profile_dataset(frame)
    assert profile.missing_cell_count == 4
    assert profile.missing_cell_ratio == round(4 / 9, 4)
    assert profile.type_counts == {
        ColumnType.IDENTIFIER: 1,
        ColumnType.NUMERIC: 1,
        ColumnType.EMPTY: 1,
    }


# ----------------------------------------------------------------- correctness on the fixtures


def independent_stats(values: list[float]) -> dict[str, float]:
    """The same statistics computed with Python's statistics module, not pandas."""
    import statistics

    q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {
        "count": len(values),
        "min": min(values),
        "max": max(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "std": statistics.stdev(values),
        "q1": q1,
        "q3": q3,
    }


def test_fixture_profile_matches_independent_calculation(client) -> None:
    import csv

    with (FIXTURES / "quality_records.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    report = upload_fixture(client, "quality_records.csv")
    profile = {column.name: column for column in report.profile.columns}

    assert report.profile.row_count == len(rows) == 51
    assert report.profile.missing_cell_count == 1
    for name in ("quantity", "unit_price", "total"):
        expected = independent_stats([float(row[name]) for row in rows])
        actual = profile[name].numeric_stats.model_dump()
        for key, value in expected.items():
            assert actual[key] == pytest.approx(value, abs=1e-6), (name, key)
    for name in rows[0]:
        values = [row[name] for row in rows]
        assert profile[name].missing_count == sum(1 for v in values if not v.strip())
        assert profile[name].distinct_count == len({v.strip() for v in values if v.strip()})


def test_outlier_pulls_the_mean_not_the_median(client) -> None:
    stats = {
        c.name: c.numeric_stats
        for c in upload_fixture(client, "quality_records.csv").profile.columns
    }
    quantity = stats["quantity"]
    assert quantity.max == 5000  # the seeded out-of-range value (R020)
    assert quantity.mean > 10 * quantity.median
