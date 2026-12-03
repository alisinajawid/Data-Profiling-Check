"""Automatic data profiling (Phase 4).

4.1  Row and column counts of the dataset.
4.2  A basic type for every column, with a plain-language reason.
4.3  Missing and distinct counts for every column, and statistics for numeric columns.
4.4  Everything returned as a DatasetProfile, including a dataset-level summary.

All values arrive as text (see services/uploads.py), so the type is inferred by
trying to read the values as booleans, numbers and dates. The rules are applied in
this order, and the first one that fits wins:

    empty        no non-missing values
    boolean      every value is true/false or yes/no
    identifier   numbers whose column name says "id" and that are (almost) all unique
    numeric      at least 95% of the values are numbers
    date         at least 95% of the values are dates in one format
    identifier   (almost) all values unique, no spaces, enough rows to judge, and
                 not mostly numbers (or the column name says "id")
    categorical  a small set of values that repeat
    text         anything else

The 95% threshold means one bad value ("abc" in a quantity column) does not change
the type; the validity checks (Phase 5) then report that value as a finding.
The inferred type describes the data. It does not guarantee what a column means.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from app.schemas.common import ColumnType
from app.schemas.profile import ColumnProfile, DatasetProfile, NumericStats

# ---------------------------------------------------------------- thresholds
# Kept here, named and documented, so the thesis can state them exactly.

TYPE_MATCH_THRESHOLD = 0.95  # share of values that must parse as a number/date
ID_UNIQUE_THRESHOLD = 0.95  # share of distinct values for a likely identifier
MIN_VALUES_FOR_ID = 5  # with fewer values, "all unique" says little
CATEGORICAL_MAX_DISTINCT = 20  # at most this many different values …
CATEGORICAL_MAX_DISTINCT_RATIO = 0.5  # … and each value repeats on average
MIXED_NUMERIC_RATIO = 0.5  # mostly numbers, but below TYPE_MATCH_THRESHOLD
SAMPLE_SIZE = 5
STAT_DECIMALS = 6  # statistics are rounded to hide float noise such as 0.30000000000000004

BOOLEAN_VALUES = {"true", "false", "yes", "no"}
ID_NAME_TOKENS = {"id", "uuid", "guid"}
ID_VALUE_PATTERN = r"\S{1,64}"  # no spaces, not too long (free text has spaces)

# Date formats tried, in order of preference when two fit equally well.
# Day-first comes before month-first: it is the convention in Kyrgyzstan and Europe.
DATE_FORMATS: list[tuple[str, str]] = [
    ("%Y-%m-%d", "YYYY-MM-DD"),
    ("%Y-%m-%d %H:%M:%S", "YYYY-MM-DD hh:mm:ss"),  # also how Excel dates arrive
    ("%Y-%m-%dT%H:%M:%S", "YYYY-MM-DDThh:mm:ss"),
    ("%Y-%m-%d %H:%M", "YYYY-MM-DD hh:mm"),
    ("%d.%m.%Y", "DD.MM.YYYY"),
    ("%d.%m.%Y %H:%M", "DD.MM.YYYY hh:mm"),
    ("%d/%m/%Y", "DD/MM/YYYY"),
    ("%m/%d/%Y", "MM/DD/YYYY"),
    ("%Y/%m/%d", "YYYY/MM/DD"),
]


@dataclass(frozen=True)
class TypeDecision:
    column_type: ColumnType
    reason: str


# ---------------------------------------------------------------- helpers


def _pct(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else "0%"


def _count(part: int, whole: int) -> str:
    """'48 of 50 values (96%)'"""
    return f"{part} of {whole} values ({_pct(part, whole)})"


def missing_mask(column: pd.Series) -> pd.Series:
    """True where a cell is missing: empty, or only spaces."""
    return column.isna() | column.astype("string").str.strip().eq("").fillna(True)


def looks_like_id_name(name: str) -> bool:
    """'id', 'record_id', 'Customer ID', 'customerId', 'uuid' → True."""
    tokens = re.split(r"[^0-9A-Za-z]+|(?<=[a-z])(?=[A-Z])", name)
    return any(token.lower() in ID_NAME_TOKENS for token in tokens if token)


def parse_numbers(values: pd.Series) -> pd.Series:
    """Numbers as floats; NaN where a value is not a finite number."""
    numbers = pd.to_numeric(values, errors="coerce")
    return numbers.where(np.isfinite(numbers))  # "inf" is not a usable number


def best_date_format(values: pd.Series) -> tuple[int, str | None]:
    """The format that parses the most values, and how many it parses."""
    best_count, best_label = 0, None
    for fmt, label in DATE_FORMATS:
        parsed = pd.to_datetime(values, format=fmt, errors="coerce")
        count = int(parsed.notna().sum())
        if count > best_count:  # ">" keeps the earlier format when tied
            best_count, best_label = count, label
    return best_count, best_label


# ---------------------------------------------------------------- 4.2 type inference


def infer_column_type(name: str, values: pd.Series) -> TypeDecision:
    """Decide the type of one column from its non-missing, stripped text values."""
    total = len(values)
    if total == 0:
        return TypeDecision(ColumnType.EMPTY, "All values are missing.")

    distinct = int(values.nunique())
    id_name = looks_like_id_name(name)

    if values.str.lower().isin(BOOLEAN_VALUES).all():
        return TypeDecision(
            ColumnType.BOOLEAN, f"All {total} values are true/false or yes/no."
        )

    numbers = parse_numbers(values)
    numeric_count = int(numbers.notna().sum())
    if numeric_count / total >= TYPE_MATCH_THRESHOLD:
        whole_numbers = bool((numbers.dropna() % 1 == 0).all())
        if id_name and whole_numbers and distinct / total >= ID_UNIQUE_THRESHOLD:
            return TypeDecision(
                ColumnType.IDENTIFIER,
                f"The column name suggests an identifier, and {_count(distinct, total)} "
                "are unique whole numbers.",
            )
        return TypeDecision(ColumnType.NUMERIC, f"{_count(numeric_count, total)} are numbers.")

    date_count, date_label = best_date_format(values)
    if date_label and date_count / total >= TYPE_MATCH_THRESHOLD:
        return TypeDecision(
            ColumnType.DATE, f"{_count(date_count, total)} are dates in the format {date_label}."
        )

    unique_enough = distinct / total >= ID_UNIQUE_THRESHOLD
    id_shaped = bool(values.str.fullmatch(ID_VALUE_PATTERN).all())
    # A column that is mostly numbers with a few bad values is a damaged number
    # column, not an identifier, unless its name says otherwise.
    mostly_numbers = numeric_count / total >= MIXED_NUMERIC_RATIO
    if (
        unique_enough
        and id_shaped
        and (id_name or (total >= MIN_VALUES_FOR_ID and not mostly_numbers))
    ):
        reason = f"{_count(distinct, total)} are unique and contain no spaces"
        if id_name:
            reason += ", and the column name suggests an identifier"
        return TypeDecision(ColumnType.IDENTIFIER, reason + ".")

    if (
        distinct <= CATEGORICAL_MAX_DISTINCT
        and distinct / total <= CATEGORICAL_MAX_DISTINCT_RATIO
    ):
        return TypeDecision(
            ColumnType.CATEGORICAL,
            f"{distinct} different values repeat across {total} rows.",
        )

    if mostly_numbers:
        return TypeDecision(
            ColumnType.TEXT,
            f"Mixed values: {_count(numeric_count, total)} are numbers, which is below "
            f"the {TYPE_MATCH_THRESHOLD:.0%} needed to treat the column as numeric.",
        )
    return TypeDecision(
        ColumnType.TEXT,
        f"{distinct} different values that are not numbers, dates or a small set of categories.",
    )


# ---------------------------------------------------------------- 4.3 numeric statistics


def numeric_stats(values: pd.Series) -> NumericStats | None:
    """Statistics over the values that are numbers; None if there are none.

    Uses pandas defaults: the sample standard deviation (divides by n - 1) and
    quartiles by linear interpolation, the same as numpy.percentile and Excel's
    QUARTILE.INC.
    """
    numbers = parse_numbers(values).dropna().astype(float)
    if numbers.empty:
        return None

    def r(value: float) -> float:
        return round(float(value), STAT_DECIMALS)

    return NumericStats(
        count=int(numbers.size),
        min=r(numbers.min()),
        max=r(numbers.max()),
        mean=r(numbers.mean()),
        median=r(numbers.median()),
        std=r(numbers.std()) if numbers.size > 1 else None,
        q1=r(numbers.quantile(0.25)),
        q3=r(numbers.quantile(0.75)),
    )


# ---------------------------------------------------------------- per column and dataset


def profile_column(name: str, column: pd.Series) -> ColumnProfile:
    rows = len(column)
    missing = missing_mask(column)
    values = column[~missing].astype(str).str.strip()
    decision = infer_column_type(name, values)
    stats = numeric_stats(values) if decision.column_type is ColumnType.NUMERIC else None
    return ColumnProfile(
        name=name,
        inferred_type=decision.column_type,
        type_reason=decision.reason,
        missing_count=int(missing.sum()),
        missing_ratio=round(float(missing.mean()), 4) if rows else 0.0,
        distinct_count=int(values.nunique()),
        numeric_stats=stats,
        sample_values=values.drop_duplicates().head(SAMPLE_SIZE).tolist(),
    )


def profile_dataset(frame: pd.DataFrame) -> DatasetProfile:
    """The whole profile: dataset counts, a summary, and one entry per column."""
    rows, column_count = int(frame.shape[0]), int(frame.shape[1])
    columns = [profile_column(str(name), frame[name]) for name in frame.columns]

    missing_cells = sum(column.missing_count for column in columns)
    cells = rows * column_count
    type_counts: dict[ColumnType, int] = {}
    for column in columns:
        type_counts[column.inferred_type] = type_counts.get(column.inferred_type, 0) + 1

    return DatasetProfile(
        row_count=rows,
        column_count=column_count,
        missing_cell_count=missing_cells,
        missing_cell_ratio=round(missing_cells / cells, 4) if cells else 0.0,
        type_counts=type_counts,
        columns=columns,
    )
