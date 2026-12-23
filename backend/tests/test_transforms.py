"""A2: unit tests for every cleaning operation and for the engine around them."""

import pandas as pd
import pytest
from pydantic import TypeAdapter, ValidationError

from app.core.errors import AppError
from app.schemas.transforms import Step
from app.services.transforms import REGISTRY, preview_id, run_steps

STEPS = TypeAdapter(list[Step])


def frame(**columns: list) -> pd.DataFrame:
    """Like a stored version: every cell is text or None."""
    return pd.DataFrame(columns, dtype=object)


def run(data: pd.DataFrame, *steps: dict):
    """Run steps; return (list of previews, final frame)."""
    results = list(run_steps(data, STEPS.validate_python(list(steps))))
    return [p for p, _ in results], results[-1][1]


def one(data: pd.DataFrame, step: dict):
    previews, out = run(data, step)
    return previews[0], out


def col(out: pd.DataFrame, name: str) -> list:
    return out[name].tolist()


# ---------------------------------------------------------------- the registry


def test_the_registry_has_the_ten_operations() -> None:
    assert list(REGISTRY) == [
        "remove_duplicates",
        "remove_empty_rows",
        "trim_whitespace",
        "change_case",
        "replace_values",
        "handle_missing",
        "convert_type",
        "standardize_dates",
        "map_categories",
        "rename_drop_columns",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        {"operation": "delete_everything"},  # not in the registry
        {"operation": "change_case", "columns": ["a"], "case": "sponge"},  # bad parameter
        {"operation": "change_case", "columns": [], "case": "lower"},  # no columns
        {"operation": "trim_whitespace", "columns": ["a"], "shell": "rm -rf /"},  # unknown field
        {"operation": "handle_missing", "column": "a", "strategy": "fill"},  # fill needs a value
        {"operation": "handle_missing", "column": "a", "strategy": "drop_rows", "fill_value": "x"},
        {"operation": "replace_values", "column": "a", "from_value": "  ", "to_value": "x"},
        {"operation": "map_categories", "column": "a", "mapping": {"M": "x", "m": "y"}, "ignore_case": True},
        {"operation": "rename_drop_columns"},  # nothing to do
        {"operation": "rename_drop_columns", "rename": {"a": "b"}, "drop": ["a"]},
        {"operation": "remove_duplicates", "columns": ["a", "a"]},
    ],
)
def test_invalid_steps_are_rejected_before_running(bad: dict) -> None:
    with pytest.raises(ValidationError):
        STEPS.validate_python([bad])


def test_unknown_columns_stop_the_step_with_its_position() -> None:
    data = frame(a=["1"])
    with pytest.raises(AppError) as error:
        run(
            data,
            {"operation": "remove_empty_rows"},
            {"operation": "change_case", "columns": ["nope"], "case": "upper"},
        )
    assert error.value.code.value == "invalid_step"
    assert error.value.message.startswith("Step 2 (Standardise text case)")
    assert error.value.details["unknown_columns"] == ["nope"]
    assert error.value.details["available_columns"] == ["a"]


ALL_STEPS = [
    {"operation": "remove_duplicates"},
    {"operation": "remove_empty_rows"},
    {"operation": "trim_whitespace", "columns": ["name"]},
    {"operation": "change_case", "columns": ["name"], "case": "upper"},
    {"operation": "replace_values", "column": "city", "from_value": "Osh", "to_value": "OSH"},
    {"operation": "handle_missing", "column": "city", "strategy": "flag"},
    {"operation": "convert_type", "column": "qty", "target": "number"},
    {"operation": "standardize_dates", "column": "day"},
    {"operation": "map_categories", "column": "city", "mapping": {"Osh": "Osh city"}},
    {"operation": "rename_drop_columns", "rename": {"qty": "quantity"}, "drop": ["day"]},
]


@pytest.mark.parametrize("step", ALL_STEPS, ids=lambda s: s["operation"])
def test_no_operation_changes_its_input(step: dict) -> None:
    data = frame(
        name=[" ali ", " ali ", None, "Bo"],
        city=["Osh", "Osh", None, None],
        qty=["1.50", "1.50", None, "x"],
        day=["05.01.2026", "05.01.2026", None, "2026-01-06"],
    )
    snapshot = data.copy(deep=True)
    one(data, step)
    pd.testing.assert_frame_equal(data, snapshot)


# ---------------------------------------------------------------- 1. remove duplicates


def test_remove_duplicates_compares_trimmed_values_and_keeps_the_first() -> None:
    data = frame(id=["1", "1 ", "2", "1"], v=["a", "a", "b", None])
    preview, out = one(data, {"operation": "remove_duplicates"})
    assert col(out, "id") == ["1", "2", "1"]
    assert preview.rows_removed == 1 and preview.removes_data
    assert preview.removed_rows[0].row_number == 2
    assert preview.removed_rows[0].values == {"id": "1 ", "v": "a"}


def test_remove_duplicates_on_key_columns_can_keep_the_last() -> None:
    data = frame(id=["R1", "R2", "R1"], v=["old", "x", "new"])
    _, out = one(data, {"operation": "remove_duplicates", "columns": ["id"], "keep": "last"})
    assert col(out, "v") == ["x", "new"]


def test_rows_with_blank_keys_are_not_duplicates_of_each_other() -> None:
    data = frame(id=[None, "  ", "R1"], v=["a", "b", "c"])
    preview, _ = one(data, {"operation": "remove_duplicates", "columns": ["id"]})
    assert preview.rows_removed == 0 and not preview.removes_data


# ---------------------------------------------------------------- 2. remove empty rows


def test_remove_empty_rows_treats_spaces_as_empty() -> None:
    data = frame(a=["1", None, "  ", "2"], b=["x", None, None, None])
    preview, out = one(data, {"operation": "remove_empty_rows"})
    assert col(out, "a") == ["1", "2"]
    assert [r.row_number for r in preview.removed_rows] == [2, 3]


# ---------------------------------------------------------------- 3. trim whitespace


def test_trim_whitespace_strips_and_collapses() -> None:
    data = frame(a=["  New   York ", "ok", "   ", None])
    preview, out = one(data, {"operation": "trim_whitespace", "columns": ["a"]})
    assert col(out, "a") == ["New York", "ok", None, None]
    assert preview.cells_changed == 2
    assert (preview.changes[0].before, preview.changes[0].after) == ("  New   York ", "New York")


def test_trim_whitespace_can_leave_inner_spaces() -> None:
    _, out = one(
        frame(a=[" a  b "]), {"operation": "trim_whitespace", "columns": ["a"], "collapse_inner": False}
    )
    assert col(out, "a") == ["a  b"]


# ---------------------------------------------------------------- 4. change case


@pytest.mark.parametrize(
    ("case", "expected"),
    [("lower", ["bishkek", None]), ("upper", ["BISHKEK", None]), ("title", ["Bishkek", None])],
)
def test_change_case(case: str, expected: list) -> None:
    _, out = one(frame(a=["bIsHkEk", None]), {"operation": "change_case", "columns": ["a"], "case": case})
    assert col(out, "a") == expected


# ---------------------------------------------------------------- 5. replace values


def test_replace_values_matches_whole_cells_only() -> None:
    data = frame(a=["N/A", " N/A ", "N/A please", "n/a"])
    preview, out = one(
        data, {"operation": "replace_values", "column": "a", "from_value": "N/A", "to_value": "unknown"}
    )
    assert col(out, "a") == ["unknown", "unknown", "N/A please", "n/a"]
    assert preview.cells_changed == 2 and not preview.removes_data


def test_replace_values_ignoring_case() -> None:
    _, out = one(
        frame(a=["n/a", "N/A"]),
        {
            "operation": "replace_values",
            "column": "a",
            "from_value": "N/A",
            "to_value": "-",
            "match_case": False,
        },
    )
    assert col(out, "a") == ["-", "-"]


def test_replacing_with_empty_counts_as_removing_data() -> None:
    preview, out = one(
        frame(a=["N/A", "x"]),
        {"operation": "replace_values", "column": "a", "from_value": "N/A", "to_value": ""},
    )
    assert col(out, "a") == [None, "x"]
    assert preview.removes_data


# ---------------------------------------------------------------- 6. handle missing values


def test_flag_missing_adds_a_column_after_the_original() -> None:
    data = frame(a=["1", None, " "], b=["x", "y", "z"])
    preview, out = one(data, {"operation": "handle_missing", "column": "a", "strategy": "flag"})
    assert list(out.columns) == ["a", "a_missing", "b"]
    assert col(out, "a_missing") == ["false", "true", "true"]
    assert preview.columns_added == ["a_missing"] and preview.cells_changed == 0
    assert not preview.removes_data


def test_flag_column_name_never_overwrites_a_column() -> None:
    data = frame(a=[None], a_missing=["keep me"])
    _, out = one(data, {"operation": "handle_missing", "column": "a", "strategy": "flag"})
    assert col(out, "a_missing") == ["keep me"] and col(out, "a_missing_2") == ["true"]
    with pytest.raises(AppError):
        one(
            data,
            {"operation": "handle_missing", "column": "a", "strategy": "flag", "flag_column": "a_missing"},
        )


def test_fill_missing_uses_the_given_value_only() -> None:
    preview, out = one(
        frame(a=["1", None, "  "]),
        {"operation": "handle_missing", "column": "a", "strategy": "fill", "fill_value": "unknown"},
    )
    assert col(out, "a") == ["1", "unknown", "unknown"]
    assert preview.cells_changed == 2


def test_drop_rows_with_missing_values() -> None:
    preview, out = one(
        frame(a=["1", None, "3"], b=["x", "y", None]),
        {"operation": "handle_missing", "column": "a", "strategy": "drop_rows"},
    )
    assert col(out, "b") == ["x", None]
    assert preview.removes_data and preview.removed_rows[0].row_number == 2


# ---------------------------------------------------------------- 7. convert type


def test_convert_to_number_reports_and_keeps_bad_values() -> None:
    data = frame(a=[" 12.50", "1e3", "007", "12,5", None])
    preview, out = one(data, {"operation": "convert_type", "column": "a", "target": "number"})
    assert col(out, "a") == ["12.5", "1000", "7", "12,5", None]
    assert preview.problem_count == 1
    assert preview.problems[0].model_dump() == {
        "row_number": 4,
        "column": "a",
        "value": "12,5",
        "reason": "not a number",
    }


def test_convert_to_boolean() -> None:
    preview, out = one(
        frame(a=["Yes", "n", "1", "FALSE", "maybe"]),
        {"operation": "convert_type", "column": "a", "target": "boolean"},
    )
    assert col(out, "a") == ["true", "false", "true", "false", "maybe"]
    assert preview.problem_count == 1


def test_convert_to_date_writes_iso_dates() -> None:
    preview, out = one(
        frame(a=["05.01.2026", "2026-13-45"]), {"operation": "convert_type", "column": "a", "target": "date"}
    )
    assert col(out, "a") == ["2026-01-05", "2026-13-45"]
    assert preview.summary.startswith("Converts a to dates") and preview.problem_count == 1


def test_convert_to_text_changes_nothing() -> None:
    preview, out = one(frame(a=["1", "x"]), {"operation": "convert_type", "column": "a", "target": "text"})
    assert col(out, "a") == ["1", "x"] and not preview.changes_anything


# ---------------------------------------------------------------- 8. standardise dates


def test_auto_reads_mixed_formats_day_first() -> None:
    data = frame(a=["2026-03-02", "03/04/2026", "05.06.2026", "2026/07/08", "soon", None])
    preview, out = one(data, {"operation": "standardize_dates", "column": "a"})
    assert col(out, "a") == ["2026-03-02", "2026-04-03", "2026-06-05", "2026-07-08", "soon", None]
    assert [p.value for p in preview.problems] == ["soon"]


def test_a_given_input_format_reads_only_that_format() -> None:
    data = frame(a=["03/04/2026", "2026-03-02"])
    _, out = one(
        data,
        {
            "operation": "standardize_dates",
            "column": "a",
            "input_format": "MM/DD/YYYY",
            "output_format": "DD.MM.YYYY",
        },
    )
    assert col(out, "a") == ["04.03.2026", "2026-03-02"]


def test_dates_are_never_shortened_by_dropping_the_time() -> None:
    data = frame(a=["2026-03-02 00:00:00", "2026-03-02 10:30:00"])
    preview, out = one(data, {"operation": "standardize_dates", "column": "a"})
    assert col(out, "a") == ["2026-03-02", "2026-03-02 10:30:00"]
    assert "would drop" in preview.problems[0].reason
    _, out = one(data, {"operation": "standardize_dates", "column": "a", "output_format": "DD.MM.YYYY hh:mm"})
    assert col(out, "a") == ["02.03.2026 00:00", "02.03.2026 10:30"]


# ---------------------------------------------------------------- 9. map category labels


def test_map_categories_leaves_unmapped_values() -> None:
    data = frame(g=["M", " f ", "x", None])
    preview, out = one(
        data,
        {
            "operation": "map_categories",
            "column": "g",
            "mapping": {"M": "Male", "F": "Female"},
            "ignore_case": True,
        },
    )
    assert col(out, "g") == ["Male", "Female", "x", None]
    assert "1 other distinct value stay" in preview.summary


def test_map_categories_is_exact_by_default() -> None:
    _, out = one(
        frame(g=["m", "M"]), {"operation": "map_categories", "column": "g", "mapping": {"M": "Male"}}
    )
    assert col(out, "g") == ["m", "Male"]


# ---------------------------------------------------------------- 10. rename or drop columns


def test_rename_and_drop() -> None:
    data = frame(a=["1"], b=["2"], c=["3"])
    preview, out = one(data, {"operation": "rename_drop_columns", "rename": {"a": "id"}, "drop": ["c"]})
    assert list(out.columns) == ["id", "b"] and col(out, "id") == ["1"]
    assert preview.columns_renamed == {"a": "id"} and preview.columns_removed == ["c"]
    assert preview.cells_changed == 0 and preview.removes_data


def test_renaming_is_not_removing_data() -> None:
    preview, _ = one(frame(a=["1"]), {"operation": "rename_drop_columns", "rename": {"a": "b"}})
    assert not preview.removes_data and preview.columns_removed == []


@pytest.mark.parametrize(
    "step",
    [
        {"operation": "rename_drop_columns", "rename": {"a": "b"}},  # b exists
        {"operation": "rename_drop_columns", "drop": ["a", "b"]},  # nothing left
    ],
)
def test_rename_drop_refuses_impossible_results(step: dict) -> None:
    with pytest.raises(AppError):
        one(frame(a=["1"], b=["2"]), step)


def test_swapping_two_column_names_works() -> None:
    _, out = one(
        frame(a=["1"], b=["2"]), {"operation": "rename_drop_columns", "rename": {"a": "b", "b": "a"}}
    )
    assert list(out.columns) == ["b", "a"] and col(out, "a") == ["2"]


# ---------------------------------------------------------------- chaining and the fingerprint


def test_each_step_numbers_rows_from_its_own_input() -> None:
    data = frame(a=[None, "x ", "y "])
    previews, _ = run(
        data, {"operation": "remove_empty_rows"}, {"operation": "trim_whitespace", "columns": ["a"]}
    )
    assert [c.row_number for c in previews[1].changes] == [1, 2]


def test_the_preview_id_depends_on_dataset_version_and_steps() -> None:
    steps = STEPS.validate_python([{"operation": "remove_empty_rows"}])
    other = STEPS.validate_python([{"operation": "remove_duplicates"}])
    base = preview_id("d1", 1, steps)
    assert base == preview_id("d1", 1, STEPS.validate_python([{"operation": "remove_empty_rows"}]))
    assert (
        len({base, preview_id("d1", 2, steps), preview_id("d2", 1, steps), preview_id("d1", 1, other)}) == 4
    )


def test_examples_are_capped_but_counts_are_complete() -> None:
    data = frame(a=[" x"] * 500)
    preview, _ = one(data, {"operation": "trim_whitespace", "columns": ["a"]})
    assert preview.cells_changed == 500 and len(preview.changes) == 20
