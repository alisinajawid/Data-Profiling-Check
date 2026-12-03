"""Dataset profile (Phase 4): a structural summary, not a quality judgement."""

from pydantic import BaseModel, Field

from app.schemas.common import CellValue, ColumnType


class NumericStats(BaseModel):
    """Statistics over the values of a numeric column that are numbers.

    Missing cells and the few non-numeric values a numeric column may contain are
    left out; `count` says how many values were used. Rounded to 6 decimal places.
    """

    count: int = Field(ge=1, description="Number of numeric values the statistics use.")
    min: float
    max: float
    mean: float
    median: float
    std: float | None = Field(
        default=None, description="Sample standard deviation (n - 1); None for a single value."
    )
    q1: float = Field(description="25th percentile (linear interpolation).")
    q3: float = Field(description="75th percentile (linear interpolation).")


class ColumnProfile(BaseModel):
    name: str
    inferred_type: ColumnType
    type_reason: str | None = Field(
        default=None, description="Why this type was chosen, e.g. '50 of 50 values (100%) are numbers.'"
    )
    missing_count: int = Field(ge=0, description="Empty cells and cells with only spaces.")
    missing_ratio: float = Field(ge=0, le=1)
    distinct_count: int = Field(ge=0, description="Different non-missing values.")
    numeric_stats: NumericStats | None = None  # only for numeric columns
    sample_values: list[CellValue] = Field(default_factory=list, max_length=5)


class DatasetProfile(BaseModel):
    row_count: int = Field(ge=0)
    column_count: int = Field(ge=0)
    missing_cell_count: int = Field(ge=0, description="Missing cells in the whole table.")
    missing_cell_ratio: float = Field(ge=0, le=1, description="missing_cell_count / (rows x columns).")
    type_counts: dict[ColumnType, int] = Field(
        default_factory=dict, description="How many columns have each inferred type."
    )
    columns: list[ColumnProfile]
