"""Rule-based data quality checks (Phase 5).

Every check produces one CheckResult with:
- the rule in plain language,
- how many rows/values were evaluated and how many failed,
- evidence: the failing rows (row_number, record_id, column, value, reason),
  capped at MAX_EVIDENCE_ITEMS so a huge file cannot produce a huge report.

Checks and when they run:

  completeness.required      one per column in config.required_columns
  uniqueness.key             one per column in config.key_columns
  uniqueness.duplicate_rows  when config.check_duplicate_rows (default: on)
  validity.range             one per config.range_rules entry
  validity.type              one per config.type_rules entry, and automatically for
                             every column profiled as numeric, date or boolean that has
                             no explicit type/date rule (values that do not fit the
                             column's own type)
  validity.date              one per config.date_rules entry
  consistency.product        one per config.consistency_rules entry

Findings carry a record_id from config.record_id_column or, if none is set, from
the first column the profile marked as an identifier.

A check whose column is not in the file is reported as "skipped" with the reason,
never silently dropped. There is no overall quality score (Phase 1.4 decision).
"""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from app.schemas.analysis_config import AnalysisConfig, DateRule, ProductRule, RangeRule, TypeRule
from app.schemas.common import CellValue, ColumnType
from app.schemas.profile import DatasetProfile
from app.schemas.quality import CheckResult, CheckStatus, Evidence, QualityDimension
from app.services.profiling import BOOLEAN_VALUES, DATE_FORMATS, missing_mask, parse_numbers

# Absolute slack added to consistency tolerances, so 0.1 × 3 = 0.30000000000000004
# is not reported as different from 0.3.
FLOAT_SLACK = 1e-9
CHECKABLE_TYPES = {ColumnType.NUMERIC, ColumnType.DATE, ColumnType.BOOLEAN}
TYPE_NOUNS = {
    ColumnType.NUMERIC: "numbers",
    ColumnType.DATE: "dates",
    ColumnType.BOOLEAN: "true/false or yes/no values",
}

# describe(index) -> (value to show, reason it failed)
Describe = Callable[[int], tuple[CellValue, str]]


def fmt(number: float) -> str:
    """5000.0 -> '5000', 0.1 -> '0.1', 1234567.891 -> '1.23457e+06' avoided."""
    return f"{number:.10g}" if abs(number) < 1e15 else f"{number:g}"


class CheckContext:
    """The data prepared once and shared by all checks."""

    def __init__(
        self,
        frame: pd.DataFrame,
        config: AnalysisConfig,
        max_evidence: int,
        id_column: str | None,
    ) -> None:
        self.frame = frame
        self.config = config
        self.max_evidence = max_evidence
        self.columns = [str(c) for c in frame.columns]
        self.missing = {c: missing_mask(frame[c]) for c in self.columns}
        self.record_ids = self.stripped(id_column) if id_column in self.columns else None

    def stripped(self, column: str) -> pd.Series:
        """Non-missing values of a column as trimmed text, keeping the row index."""
        values = self.frame[column][~self.missing[column]]
        return values.astype(str).str.strip()

    def record_id(self, index: int) -> str | None:
        if self.record_ids is None or index not in self.record_ids.index:
            return None
        return str(self.record_ids[index])

    def result(
        self,
        *,
        check_id: str,
        dimension: QualityDimension,
        column: str | None,
        rule: str,
        evaluated: int,
        failed_index: pd.Index,
        describe: Describe,
        message: str | None = None,
    ) -> CheckResult:
        failed = len(failed_index)
        evidence = []
        for index in failed_index[: self.max_evidence]:
            value, reason = describe(int(index))
            evidence.append(
                Evidence(
                    row_number=int(index) + 1,  # 1-based, header not counted
                    record_id=self.record_id(int(index)),
                    column=column,
                    value=value,
                    reason=reason,
                )
            )
        return CheckResult(
            check_id=check_id,
            dimension=dimension,
            column=column,
            rule=rule,
            status=CheckStatus.FAILED if failed else CheckStatus.PASSED,
            evaluated_count=evaluated,
            failed_count=failed,
            evidence=evidence,
            evidence_truncated=failed > len(evidence),
            message=message,
        )


def skipped(
    check_id: str, dimension: QualityDimension, column: str | None, rule: str, message: str
) -> CheckResult:
    return CheckResult(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=rule,
        status=CheckStatus.SKIPPED,
        evaluated_count=0,
        failed_count=0,
        message=message,
    )


def not_in_file(column: str) -> str:
    return f"The column '{column}' is not in the file, so this check was not run."


# ---------------------------------------------------------------- 5.1 completeness


def check_required(ctx: CheckContext, column: str) -> CheckResult:
    check_id, dimension = "completeness.required", QualityDimension.COMPLETENESS
    rule = f"{column} is required (must not be blank)"
    if column not in ctx.columns:
        return skipped(check_id, dimension, column, rule, not_in_file(column))
    missing = ctx.missing[column]
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=rule,
        evaluated=len(ctx.frame),
        failed_index=ctx.frame.index[missing],
        describe=lambda i: (None, "value is missing"),
    )


# ---------------------------------------------------------------- 5.2 uniqueness


def check_key(ctx: CheckContext, column: str) -> CheckResult:
    """Every repeat of an earlier value fails; the first occurrence does not."""
    check_id, dimension = "uniqueness.key", QualityDimension.UNIQUENESS
    rule = f"{column} values must be unique"
    if column not in ctx.columns:
        return skipped(check_id, dimension, column, rule, not_in_file(column))
    values = ctx.stripped(column)
    repeat = values.duplicated(keep="first")
    first_row = {value: index for index, value in values[~repeat].items()}
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=rule,
        evaluated=len(values),
        failed_index=values.index[repeat],
        describe=lambda i: (values[i], f"duplicate of row {first_row[values[i]] + 1}"),
        message="Blank values are not compared here; they are counted by completeness.",
    )


def check_duplicate_rows(ctx: CheckContext) -> CheckResult:
    check_id, dimension = "uniqueness.duplicate_rows", QualityDimension.UNIQUENESS
    rule = "no two rows may be identical in every column"
    # Compare trimmed text, with every kind of blank treated the same.
    normalized = pd.DataFrame(
        {c: ctx.frame[c].astype(str).str.strip().where(~ctx.missing[c], "") for c in ctx.columns}
    )
    all_blank = pd.concat([ctx.missing[c] for c in ctx.columns], axis=1).all(axis=1)
    keys = pd.Series(list(normalized.itertuples(index=False, name=None)), index=normalized.index)
    repeat = keys.duplicated(keep="first") & ~all_blank
    first_row = {key: index for index, key in keys[~repeat & ~all_blank].items()}
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=None,
        rule=rule,
        evaluated=int((~all_blank).sum()),
        failed_index=keys.index[repeat],
        describe=lambda i: (None, f"identical to row {first_row[keys[i]] + 1}"),
    )


# ---------------------------------------------------------------- 5.3 validity


def check_range(ctx: CheckContext, rule: RangeRule) -> CheckResult:
    check_id, dimension, column = "validity.range", QualityDimension.VALIDITY, rule.column
    if rule.min is not None and rule.max is not None:
        text = f"{column} must be between {fmt(rule.min)} and {fmt(rule.max)}"
    elif rule.min is not None:
        text = f"{column} must be at least {fmt(rule.min)}"
    else:
        text = f"{column} must be at most {fmt(rule.max)}"
    if column not in ctx.columns:
        return skipped(check_id, dimension, column, text, not_in_file(column))

    values = ctx.stripped(column)
    numbers = parse_numbers(values).dropna()
    too_low = numbers < rule.min if rule.min is not None else False
    too_high = numbers > rule.max if rule.max is not None else False
    failed = numbers[too_low | too_high]
    not_numbers = len(values) - len(numbers)

    def describe(i: int) -> tuple[CellValue, str]:
        number = numbers[i]
        if rule.min is not None and number < rule.min:
            return values[i], f"{fmt(number)} is less than the minimum {fmt(rule.min)}"
        return values[i], f"{fmt(number)} is greater than the maximum {fmt(rule.max)}"

    note = None
    if not_numbers:
        note = f"{not_numbers} value(s) are not numbers and were not range-checked."
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=text,
        evaluated=len(numbers),
        failed_index=failed.index,
        describe=describe,
        message=note,
    )


def best_strftime(values: pd.Series) -> tuple[str, str]:
    """The (strftime, label) date format that fits the most values."""
    best = DATE_FORMATS[0]
    best_count = -1
    for fmt_code, label in DATE_FORMATS:
        count = int(pd.to_datetime(values, format=fmt_code, errors="coerce").notna().sum())
        if count > best_count:
            best, best_count = (fmt_code, label), count
    return best


def check_type(
    ctx: CheckContext, column: str, expected: ColumnType, inferred: bool = False
) -> CheckResult:
    check_id, dimension = "validity.type", QualityDimension.VALIDITY
    noun = TYPE_NOUNS.get(expected, f"{expected.value} values")
    text = (
        f"{column} should contain only {noun} (the column was profiled as {expected.value})"
        if inferred
        else f"{column} must contain only {noun}"
    )
    if column not in ctx.columns:
        return skipped(check_id, dimension, column, text, not_in_file(column))
    if expected not in CHECKABLE_TYPES:
        return skipped(
            check_id,
            dimension,
            column,
            text,
            "Only numeric, date and boolean types can be checked; any text is valid as "
            f"{expected.value}.",
        )

    values = ctx.stripped(column)
    if expected is ColumnType.NUMERIC:
        ok = parse_numbers(values).notna()
        reason = "is not a number"
    elif expected is ColumnType.DATE:
        code, label = best_strftime(values)
        ok = pd.to_datetime(values, format=code, errors="coerce").notna()
        reason = f"is not a date in the format {label} used by the rest of the column"
    else:
        ok = values.str.lower().isin(BOOLEAN_VALUES)
        reason = "is not true/false or yes/no"

    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=text,
        evaluated=len(values),
        failed_index=values.index[~ok],
        describe=lambda i: (values[i], f"'{values[i]}' {reason}"),
    )


def check_date(ctx: CheckContext, rule: DateRule) -> CheckResult:
    check_id, dimension, column = "validity.date", QualityDimension.VALIDITY, rule.column
    text = (
        f"{column} must be a date in the format {rule.format}"
        if rule.format
        else f"{column} must be a date"
    )
    if column not in ctx.columns:
        return skipped(check_id, dimension, column, text, not_in_file(column))

    values = ctx.stripped(column)
    if rule.format:
        ok = pd.to_datetime(values, format=rule.format, errors="coerce").notna()
        reason = f"cannot be read as a date in the format {rule.format}"
    else:  # accept any of the common formats
        ok = pd.Series(False, index=values.index)
        for code, _ in DATE_FORMATS:
            ok |= pd.to_datetime(values, format=code, errors="coerce").notna()
        reason = "cannot be read as a date"
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=column,
        rule=text,
        evaluated=len(values),
        failed_index=values.index[~ok],
        describe=lambda i: (values[i], f"'{values[i]}' {reason}"),
    )


# ---------------------------------------------------------------- 5.4 consistency


def check_product(ctx: CheckContext, rule: ProductRule) -> CheckResult:
    check_id, dimension = "consistency.product", QualityDimension.CONSISTENCY
    total_col, factors = rule.total_column, rule.factor_columns
    text = (
        f"{rule.name}: {total_col} must equal {' × '.join(factors)} "
        f"(tolerance ±{fmt(rule.tolerance)})"
    )
    absent = [c for c in [total_col, *factors] if c not in ctx.columns]
    if absent:
        return skipped(
            check_id, dimension, total_col, text,
            f"Column(s) not in the file: {', '.join(absent)}; this check was not run.",
        )

    def numbers(column: str) -> pd.Series:
        return parse_numbers(ctx.frame[column].astype(str).str.strip().where(~ctx.missing[column]))

    total = numbers(total_col)
    factor_values = [numbers(c) for c in factors]
    expected = factor_values[0].copy()
    for series in factor_values[1:]:
        expected = expected * series
    usable = total.notna() & expected.notna()
    difference = (total - expected).abs()
    failed = usable & (difference > rule.tolerance + FLOAT_SLACK)

    def describe(i: int) -> tuple[CellValue, str]:
        parts = " × ".join(fmt(series[i]) for series in factor_values)
        return (
            str(ctx.frame[total_col][i]).strip(),
            f"expected {parts} = {fmt(expected[i])}, found {fmt(total[i])} "
            f"(difference {fmt(difference[i])})",
        )

    skipped_rows = int((~usable).sum())
    note = None
    if skipped_rows:
        note = f"{skipped_rows} row(s) were not checked because a value is missing or not a number."
    return ctx.result(
        check_id=check_id,
        dimension=dimension,
        column=total_col,
        rule=text,
        evaluated=int(usable.sum()),
        failed_index=ctx.frame.index[failed],
        describe=describe,
        message=note,
    )


# ---------------------------------------------------------------- all checks


def record_id_column(config: AnalysisConfig, profile: DatasetProfile) -> str | None:
    """The configured id column, or else the first column profiled as an identifier."""
    if config.record_id_column:
        return config.record_id_column
    for column in profile.columns:
        if column.inferred_type is ColumnType.IDENTIFIER:
            return column.name
    return None


def run_quality_checks(
    frame: pd.DataFrame,
    config: AnalysisConfig,
    profile: DatasetProfile,
    max_evidence: int = 100,
) -> list[CheckResult]:
    """Run every configured (and automatic) check, grouped by dimension."""
    ctx = CheckContext(frame, config, max_evidence, record_id_column(config, profile))
    results: list[CheckResult] = []

    results += [check_required(ctx, column) for column in config.required_columns]

    results += [check_key(ctx, column) for column in config.key_columns]
    if config.check_duplicate_rows:
        results.append(check_duplicate_rows(ctx))

    results += [check_range(ctx, rule) for rule in config.range_rules]
    results += [check_type(ctx, rule.column, rule.expected_type) for rule in config.type_rules]
    results += [check_date(ctx, rule) for rule in config.date_rules]
    # Automatic type checks: the profile decided the column's type; report the
    # values that do not fit it. Skipped where the user already gave a rule.
    explicit = {rule.column for rule in config.type_rules} | {r.column for r in config.date_rules}
    for column in profile.columns:
        if column.inferred_type in CHECKABLE_TYPES and column.name not in explicit:
            results.append(check_type(ctx, column.name, column.inferred_type, inferred=True))

    results += [check_product(ctx, rule) for rule in config.consistency_rules]
    return results
