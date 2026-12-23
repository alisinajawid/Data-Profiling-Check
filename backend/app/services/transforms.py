"""The transformation engine (A2): a registry of cleaning operations.

Every operation is one function  run(frame, step) -> Outcome  that returns a NEW
frame and never changes its input. The same function is used for the preview and
for applying, so what the user approves is exactly what gets written.

What the user sees is computed generically from the frame before and after
(describe()): rows removed, cells changed, columns added/removed/renamed, with
capped examples. Operations only add what a diff cannot know: a one-sentence
summary, renamed columns, and values they could not handle ("problems"), which
always stay unchanged and are reported, never dropped.

Conventions shared with profiling and the quality checks:
- every cell is text or missing; empty and spaces-only cells count as missing;
- row_number is 1-based and does not count the header row;
- no operation invents values (no statistical imputation).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.core.errors import AppError, ErrorCode
from app.schemas.transforms import (
    CellChange,
    ChangeCase,
    ConvertType,
    HandleMissing,
    MapCategories,
    RemovedRow,
    RemoveDuplicates,
    RemoveEmptyRows,
    RenameDropColumns,
    ReplaceValues,
    StandardizeDates,
    StepBase,
    StepPreview,
    TrimWhitespace,
    ValueProblem,
)
from app.services.profiling import DATE_FORMATS, best_date_format, missing_mask, parse_numbers

MAX_EXAMPLES = 20  # examples per list in a preview, so a huge file gives a small preview

TRUE_WORDS = {"true", "yes", "y", "1", "t"}
FALSE_WORDS = {"false", "no", "n", "0", "f"}
LABEL_TO_FORMAT = {label: fmt for fmt, label in DATE_FORMATS}


class StepError(Exception):
    """The step cannot run on this data (e.g. a column that does not exist)."""

    def __init__(self, message: str, **details: Any) -> None:
        super().__init__(message)
        self.message = message
        self.details = details


class Problems:
    """Values a step could not handle: counted in full, examples capped."""

    def __init__(self) -> None:
        self.count = 0
        self.examples: list[ValueProblem] = []

    def add(self, column: str, rows: pd.Series, reason: Callable[[Any], str]) -> None:
        """rows: the original values that failed, indexed by row."""
        self.count += int(rows.size)
        for index, value in rows.items():
            if len(self.examples) >= MAX_EXAMPLES:
                break
            self.examples.append(
                ValueProblem(row_number=int(index) + 1, column=column, value=value, reason=reason(value))
            )


@dataclass
class Outcome:
    frame: pd.DataFrame
    summary: str
    renamed: dict[str, str] = field(default_factory=dict)
    problems: Problems = field(default_factory=Problems)
    erases_values: bool = False  # cells set to empty on purpose (counts as removing data)


# ---------------------------------------------------------------- helpers


def require_columns(frame: pd.DataFrame, columns: list[str]) -> None:
    unknown = [c for c in columns if c not in frame.columns]
    if unknown:
        raise StepError(
            f"Column(s) not in this version: {', '.join(unknown)}.",
            unknown_columns=unknown,
            available_columns=[str(c) for c in frame.columns],
        )


def map_values(series: pd.Series, mask: pd.Series, func: Callable[[str], Any]) -> pd.Series:
    """A copy of series with func applied to the cells where mask is true."""
    out = series.copy()
    if mask.any():
        out[mask] = [func(str(v)) for v in series[mask]]
    return out


def stripped(series: pd.Series) -> tuple[pd.Series, pd.Series]:
    """(non-missing mask, the values as trimmed text where present)."""
    present = ~missing_mask(series)
    text = series.where(~present, series.astype(str).str.strip())
    return present, text


def plural(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def quote(value: str) -> str:
    return f"'{value}'" if value != "" else "empty"


# ---------------------------------------------------------------- 1. remove duplicate rows


def remove_duplicates(frame: pd.DataFrame, step: RemoveDuplicates) -> Outcome:
    columns = step.columns or [str(c) for c in frame.columns]
    require_columns(frame, columns)
    # Same comparison as the duplicate-rows check: trimmed text, all blanks alike.
    missing = pd.DataFrame({c: missing_mask(frame[c]) for c in columns})
    normalized = pd.DataFrame({c: frame[c].astype(str).str.strip().where(~missing[c], "") for c in columns})
    all_blank = missing.all(axis=1)  # blank rows (or blank keys) are not duplicates of each other
    repeat = normalized.duplicated(keep=step.keep) & ~all_blank
    compared = "every column" if not step.columns else ", ".join(columns)
    return Outcome(
        frame=frame[~repeat],
        summary=f"Removes {plural(int(repeat.sum()), 'repeated row')} (comparing {compared}; "
        f"keeps the {step.keep} one).",
    )


# ---------------------------------------------------------------- 2. remove empty rows


def remove_empty_rows(frame: pd.DataFrame, step: RemoveEmptyRows) -> Outcome:
    empty = pd.concat([missing_mask(frame[c]) for c in frame.columns], axis=1).all(axis=1)
    return Outcome(
        frame=frame[~empty],
        summary=f"Removes {plural(int(empty.sum()), 'row')} in which every cell is empty.",
    )


# ---------------------------------------------------------------- 3. trim whitespace

SPACES = re.compile(r"\s+")


def trim_whitespace(frame: pd.DataFrame, step: TrimWhitespace) -> Outcome:
    require_columns(frame, step.columns)
    out = frame.copy()

    def clean(value: str) -> str | None:
        value = SPACES.sub(" ", value) if step.collapse_inner else value
        return value.strip() or None  # a cell of only spaces becomes truly empty

    for column in step.columns:
        out[column] = map_values(frame[column], frame[column].notna(), clean)
    inner = " and repeated spaces inside values" if step.collapse_inner else ""
    return Outcome(
        frame=out,
        summary=f"Removes spaces at the start and end{inner} in {', '.join(step.columns)}.",
    )


# ---------------------------------------------------------------- 4. change case

CASE_FUNCTIONS: dict[str, Callable[[str], str]] = {
    "lower": str.lower,
    "upper": str.upper,
    "title": str.title,
}
CASE_NAMES = {"lower": "lower case", "upper": "UPPER CASE", "title": "Title Case"}


def change_case(frame: pd.DataFrame, step: ChangeCase) -> Outcome:
    require_columns(frame, step.columns)
    out = frame.copy()
    for column in step.columns:
        out[column] = map_values(frame[column], frame[column].notna(), CASE_FUNCTIONS[step.case])
    return Outcome(frame=out, summary=f"Writes {', '.join(step.columns)} in {CASE_NAMES[step.case]}.")


# ---------------------------------------------------------------- 5. replace values


def replace_values(frame: pd.DataFrame, step: ReplaceValues) -> Outcome:
    require_columns(frame, [step.column])
    present, text = stripped(frame[step.column])
    target = step.from_value.strip()
    if step.match_case:
        match = present & text.eq(target)
    else:
        match = present & text.str.lower().eq(target.lower())
    match = match.fillna(False).astype(bool)
    new_value = step.to_value.strip() or None
    out = frame.copy()
    out.loc[match, step.column] = new_value
    count = int(match.sum())
    return Outcome(
        frame=out,
        summary=f"Replaces {plural(count, 'cell')} {quote(target)} with "
        f"{quote(step.to_value.strip())} in {step.column}.",
        erases_values=new_value is None and count > 0,
    )


# ---------------------------------------------------------------- 6. handle missing values


def free_name(frame: pd.DataFrame, wanted: str) -> str:
    name, n = wanted, 2
    while name in frame.columns:
        name, n = f"{wanted}_{n}", n + 1
    return name


def handle_missing(frame: pd.DataFrame, step: HandleMissing) -> Outcome:
    require_columns(frame, [step.column])
    missing = missing_mask(frame[step.column])
    count = int(missing.sum())

    if step.strategy == "drop_rows":
        return Outcome(
            frame=frame[~missing],
            summary=f"Removes {plural(count, 'row')} where {step.column} is empty.",
        )

    out = frame.copy()
    if step.strategy == "fill":
        out.loc[missing, step.column] = step.fill_value
        return Outcome(
            frame=out,
            summary=f"Fills {plural(count, 'empty cell')} in {step.column} with {quote(step.fill_value or '')}.",
        )

    if step.flag_column and step.flag_column in frame.columns:
        raise StepError(f"A column named {step.flag_column} already exists.", column=step.flag_column)
    name = step.flag_column or free_name(frame, f"{step.column}_missing")
    position = list(frame.columns).index(step.column) + 1
    flags = pd.Series(np.where(missing, "true", "false"), index=frame.index, dtype=object)
    out.insert(position, name, flags)
    return Outcome(
        frame=out,
        summary=f"Adds the column {name}: true for the {plural(count, 'row')} where {step.column} "
        "is empty, false elsewhere. No values are changed.",
    )


# ---------------------------------------------------------------- 7. convert type


def canonical_number(value: float) -> str:
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def convert_type(frame: pd.DataFrame, step: ConvertType) -> Outcome:
    require_columns(frame, [step.column])
    column = step.column
    if step.target == "date":
        outcome = standardize_dates(frame, StandardizeDates(operation="standardize_dates", column=column))
        kept = (
            f" {plural(outcome.problems.count, 'value')} that cannot be read stay unchanged."
            if outcome.problems.count
            else ""
        )
        outcome.summary = f"Converts {column} to dates written as YYYY-MM-DD.{kept}"
        return outcome
    if step.target == "text":
        return Outcome(
            frame=frame.copy(),
            summary=f"Every value is already stored as text, so {column} does not change.",
        )

    present, text = stripped(frame[column])
    problems = Problems()
    out = frame.copy()
    if step.target == "number":
        numbers = parse_numbers(text.where(present))
        ok = present & numbers.notna()
        out.loc[ok, column] = [canonical_number(float(v)) for v in numbers[ok]]
        problems.add(column, frame[column][present & ~ok], lambda _: "not a number")
        what = "numbers in one standard form (e.g. ' 12.50' → '12.5')"
    else:  # boolean
        lower = text.where(present).str.lower()
        is_true, is_false = present & lower.isin(TRUE_WORDS), present & lower.isin(FALSE_WORDS)
        out.loc[is_true, column] = "true"
        out.loc[is_false, column] = "false"
        problems.add(
            column, frame[column][present & ~is_true & ~is_false], lambda _: "not true/false, yes/no or 1/0"
        )
        what = "true or false (from true/false, yes/no, y/n, 1/0)"
    fits = "does not fit stays" if problems.count == 1 else "do not fit stay"
    kept = f" {plural(problems.count, 'value')} that {fits} unchanged." if problems.count else ""
    return Outcome(frame=out, summary=f"Writes {column} as {what}.{kept}", problems=problems)


# ---------------------------------------------------------------- 8. standardise dates


def standardize_dates(frame: pd.DataFrame, step: StandardizeDates) -> Outcome:
    require_columns(frame, [step.column])
    column = step.column
    present, text = stripped(frame[column])
    values = text[present]

    if step.input_format == "auto":
        _, best = best_date_format(values) if not values.empty else (0, None)
        labels = [best] if best else []
        labels += [label for _, label in DATE_FORMATS if label != best]
    else:
        labels = [step.input_format]

    parsed = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    for label in labels:
        todo = parsed.isna()
        if not todo.any():
            break
        parsed[todo] = pd.to_datetime(values[todo], format=LABEL_TO_FORMAT[label], errors="coerce")

    output = LABEL_TO_FORMAT[step.output_format]
    keeps_time = any(code in output for code in ("%H", "%M", "%S"))
    has_time = parsed.notna() & (parsed != parsed.dt.normalize())
    loses_time = has_time & (not keeps_time)
    ok = parsed.notna() & ~loses_time

    problems = Problems()
    source = "any known format" if step.input_format == "auto" else step.input_format
    problems.add(column, frame[column][parsed[parsed.isna()].index], lambda _: f"not a date in {source}")
    problems.add(
        column,
        frame[column][loses_time[loses_time].index],
        lambda _: f"has a time of day that {step.output_format} would drop",
    )
    out = frame.copy()
    if ok.any():
        out.loc[ok[ok].index, column] = parsed[ok].dt.strftime(output).tolist()
    kept = f" {plural(problems.count, 'value')} that cannot be read stay unchanged." if problems.count else ""
    return Outcome(
        frame=out,
        summary=f"Writes the dates in {column} as {step.output_format}.{kept}",
        problems=problems,
    )


# ---------------------------------------------------------------- 9. map category labels


def map_categories(frame: pd.DataFrame, step: MapCategories) -> Outcome:
    require_columns(frame, [step.column])
    present, text = stripped(frame[step.column])

    def key(value: str) -> str:
        return value.strip().lower() if step.ignore_case else value.strip()

    table = {key(k): v.strip() or None for k, v in step.mapping.items()}
    keys = text[present].map(key)
    hit = keys.isin(table.keys())
    out = frame.copy()
    if hit.any():
        out.loc[hit[hit].index, step.column] = keys[hit].map(table).tolist()
    unmapped = int(keys[~hit].nunique())
    rest = f" {plural(unmapped, 'other distinct value')} stay as they are." if unmapped else ""
    return Outcome(
        frame=out,
        summary=f"Relabels {plural(int(hit.sum()), 'cell')} in {step.column} using "
        f"{plural(len(table), 'mapping')}.{rest}",
        erases_values=any(v is None for v in table.values()) and bool(hit.any()),
    )


# ---------------------------------------------------------------- 10. rename or drop columns


def rename_drop_columns(frame: pd.DataFrame, step: RenameDropColumns) -> Outcome:
    require_columns(frame, list(step.rename) + step.drop)
    remaining = [str(c) for c in frame.columns if c not in step.drop]
    if not remaining:
        raise StepError("A dataset must keep at least one column.")
    final = [step.rename.get(c, c) for c in remaining]
    repeated = sorted({n for n in final if final.count(n) > 1})
    if repeated:
        raise StepError(
            f"After this step two columns would have the same name: {', '.join(repeated)}.",
            repeated_columns=repeated,
        )
    renamed = {old: new for old, new in step.rename.items() if old != new}
    out = frame.drop(columns=step.drop).rename(columns=renamed)
    parts = []
    if renamed:
        parts.append("renames " + ", ".join(f"{old} → {new}" for old, new in renamed.items()))
    if step.drop:
        parts.append("drops " + ", ".join(step.drop))
    text = "; ".join(parts) or "changes nothing (every new name equals the old one)"
    return Outcome(frame=out, summary=text[0].upper() + text[1:] + ".", renamed=renamed)


# ---------------------------------------------------------------- the registry


@dataclass(frozen=True)
class Operation:
    name: str
    label: str
    model: type[StepBase]
    run: Callable[[pd.DataFrame, Any], Outcome]
    removes_data: str  # "never" | "always" | "depends" (shown before choosing the step)


REGISTRY: dict[str, Operation] = {
    op.name: op
    for op in [
        Operation(
            "remove_duplicates", "Remove duplicate rows", RemoveDuplicates, remove_duplicates, "always"
        ),
        Operation("remove_empty_rows", "Remove empty rows", RemoveEmptyRows, remove_empty_rows, "always"),
        Operation("trim_whitespace", "Trim whitespace", TrimWhitespace, trim_whitespace, "never"),
        Operation("change_case", "Standardise text case", ChangeCase, change_case, "never"),
        Operation("replace_values", "Replace values", ReplaceValues, replace_values, "depends"),
        Operation("handle_missing", "Handle missing values", HandleMissing, handle_missing, "depends"),
        Operation("convert_type", "Convert type", ConvertType, convert_type, "never"),
        Operation("standardize_dates", "Standardise dates", StandardizeDates, standardize_dates, "never"),
        Operation("map_categories", "Map category labels", MapCategories, map_categories, "depends"),
        Operation(
            "rename_drop_columns", "Rename or drop columns", RenameDropColumns, rename_drop_columns, "depends"
        ),
    ]
}


# ---------------------------------------------------------------- describing a step


def same(a: pd.Series, b: pd.Series) -> pd.Series:
    """Cell-by-cell equality where two missing cells are equal."""
    a_missing, b_missing = a.isna(), b.isna()
    equal = (a.astype(object) == b.astype(object)) & ~a_missing & ~b_missing
    return equal | (a_missing & b_missing)


def clean_cell(value: Any) -> Any:
    return None if value is None or (isinstance(value, float) and np.isnan(value)) else value


def describe(index: int, step: StepBase, before: pd.DataFrame, outcome: Outcome) -> StepPreview:
    after, renamed = outcome.frame, outcome.renamed
    source_of = {new: old for old, new in renamed.items()}
    before_columns = [str(c) for c in before.columns]
    after_columns = [str(c) for c in after.columns]

    removed_index = before.index.difference(after.index)
    removed_rows = [
        RemovedRow(row_number=int(i) + 1, values={c: clean_cell(before.at[i, c]) for c in before_columns})
        for i in removed_index[:MAX_EXAMPLES]
    ]

    cells_changed, changes = 0, []
    for column in after_columns:
        source = source_of.get(column, column)
        if source not in before.columns:
            continue  # a new column: reported in columns_added
        old, new = before.loc[after.index, source], after[column]
        differs = ~same(old, new)
        count = int(differs.sum())
        cells_changed += count
        for i in differs[differs].index[: max(0, MAX_EXAMPLES - len(changes))]:
            changes.append(
                CellChange(
                    row_number=int(i) + 1, column=column, before=clean_cell(old[i]), after=clean_cell(new[i])
                )
            )

    columns_removed = [c for c in before_columns if c not in renamed and c not in after_columns]
    columns_added = [c for c in after_columns if c not in source_of and c not in before_columns]
    rows_removed = int(removed_index.size)
    operation = REGISTRY[step.operation]  # type: ignore[attr-defined]
    return StepPreview(
        index=index,
        operation=operation.name,
        label=operation.label,
        summary=outcome.summary,
        removes_data=bool(rows_removed or columns_removed or outcome.erases_values),
        rows_before=int(before.shape[0]),
        rows_after=int(after.shape[0]),
        rows_removed=rows_removed,
        columns_before=before_columns,
        columns_after=after_columns,
        columns_added=columns_added,
        columns_removed=columns_removed,
        columns_renamed=renamed,
        cells_changed=cells_changed,
        changes=changes,
        removed_rows=removed_rows,
        problem_count=outcome.problems.count,
        problems=outcome.problems.examples,
    )


# ---------------------------------------------------------------- running steps


def run_steps(frame: pd.DataFrame, steps: list[StepBase]) -> Iterator[tuple[StepPreview, pd.DataFrame]]:
    """Run the steps in order; yield each step's preview and the frame it produces.

    Each step starts from the previous step's result, renumbered from row 1, so a
    step's row numbers match the version it will be applied to.
    """
    current = frame.reset_index(drop=True)
    for index, step in enumerate(steps):
        operation = REGISTRY[step.operation]  # type: ignore[attr-defined]
        try:
            outcome = operation.run(current, step)
        except StepError as exc:
            raise AppError(
                ErrorCode.INVALID_STEP,
                f"Step {index + 1} ({operation.label}): {exc.message}",
                details={"step": index, "operation": operation.name, **exc.details},
            ) from exc
        preview = describe(index, step, current, outcome)
        current = outcome.frame.reset_index(drop=True)
        yield preview, current


def preview_id(dataset_id: object, version: int, steps: list[StepBase]) -> str:
    """A fingerprint of (dataset, version, exact steps): apply must send the same one."""
    payload = {
        "dataset": str(dataset_id),
        "version": version,
        "steps": [step.model_dump(mode="json") for step in steps],
    }
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def step_parameters(step: StepBase) -> dict:
    """The step as stored in history: its parameters without the operation name."""
    return step.model_dump(mode="json", exclude={"operation"})  # type: ignore[arg-type]
