"""Cleaning steps, previews and applied steps (A2).

A step is {"operation": "<name>", ...parameters}. The "operation" field picks the
parameter model below (a discriminated union), so:
- an unknown operation is rejected before any data is touched;
- every parameter has a type, limits and a description (also used later as the
  tool schema the AI planner must follow);
- extra, unknown fields are refused instead of silently ignored.

No operation invents values: there is no statistical imputation. Steps that can
remove data say so (removes_data) and need explicit confirmation to apply.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import CellValue
from app.schemas.workspace import DatasetOut, DatasetVersionOut

MAX_COLUMNS_PER_STEP = 500
MAX_MAPPING_ENTRIES = 500
MAX_STEPS = 20

ColumnName = Annotated[str, Field(min_length=1, max_length=255)]
ColumnList = Annotated[list[ColumnName], Field(min_length=1, max_length=MAX_COLUMNS_PER_STEP)]
Value = Annotated[str, Field(max_length=1000)]

# The date formats a user can choose; the same list profiling uses (services/profiling.py).
DateFormatLabel = Literal[
    "YYYY-MM-DD",
    "YYYY-MM-DD hh:mm:ss",
    "YYYY-MM-DDThh:mm:ss",
    "YYYY-MM-DD hh:mm",
    "DD.MM.YYYY",
    "DD.MM.YYYY hh:mm",
    "DD/MM/YYYY",
    "MM/DD/YYYY",
    "YYYY/MM/DD",
]


class StepBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _unique(names: list[str], what: str) -> None:
    repeated = sorted({n for n in names if names.count(n) > 1})
    if repeated:
        raise ValueError(f"{what} lists a column more than once: {', '.join(repeated)}")


# ---------------------------------------------------------------- the 10 operations


class RemoveDuplicates(StepBase):
    """Remove rows that repeat an earlier (or later) row."""

    operation: Literal["remove_duplicates"]
    columns: list[ColumnName] | None = Field(
        default=None,
        max_length=MAX_COLUMNS_PER_STEP,
        description="Compare only these columns (e.g. a key). Empty or missing: compare every column.",
    )
    keep: Literal["first", "last"] = Field(
        default="first", description="Which of the repeated rows stays."
    )

    @model_validator(mode="after")
    def _check(self) -> RemoveDuplicates:
        if self.columns:
            _unique(self.columns, "columns")
        return self


class RemoveEmptyRows(StepBase):
    """Remove rows where every cell is empty."""

    operation: Literal["remove_empty_rows"]


class TrimWhitespace(StepBase):
    """Remove spaces at the start and end of values (and repeated spaces inside)."""

    operation: Literal["trim_whitespace"]
    columns: ColumnList
    collapse_inner: bool = Field(
        default=True, description='Also turn repeated spaces inside a value into one ("New  York").'
    )


class ChangeCase(StepBase):
    """Write text in lower case, UPPER CASE or Title Case."""

    operation: Literal["change_case"]
    columns: ColumnList
    case: Literal["lower", "upper", "title"]


class ReplaceValues(StepBase):
    """Replace one exact value with another in a column."""

    operation: Literal["replace_values"]
    column: ColumnName
    from_value: Annotated[str, Field(min_length=1, max_length=1000)] = Field(
        description="Whole cell value to find (spaces around it are ignored)."
    )
    to_value: Value = Field(description="New value. Empty text makes the cell empty.")
    match_case: bool = Field(default=True, description="If false, 'Bishkek' also matches 'BISHKEK'.")

    @model_validator(mode="after")
    def _check(self) -> ReplaceValues:
        if self.from_value.strip() == "":
            raise ValueError("from_value cannot be only spaces; use handle_missing for empty cells")
        return self


class HandleMissing(StepBase):
    """Deal with empty cells in one column: mark them, fill them with a fixed value, or drop the rows."""

    operation: Literal["handle_missing"]
    column: ColumnName
    strategy: Literal["flag", "fill", "drop_rows"]
    fill_value: Value | None = Field(
        default=None, description="Required for 'fill': the fixed value to write (no guessing)."
    )
    flag_column: ColumnName | None = Field(
        default=None, description="For 'flag': name of the new true/false column (default <column>_missing)."
    )

    @model_validator(mode="after")
    def _check(self) -> HandleMissing:
        if self.strategy == "fill" and (self.fill_value is None or self.fill_value.strip() == ""):
            raise ValueError("strategy 'fill' needs a non-empty fill_value")
        if self.strategy != "fill" and self.fill_value is not None:
            raise ValueError("fill_value is only used with strategy 'fill'")
        if self.strategy != "flag" and self.flag_column is not None:
            raise ValueError("flag_column is only used with strategy 'flag'")
        return self


class ConvertType(StepBase):
    """Rewrite values in one standard form for a type; values that do not fit are reported and kept."""

    operation: Literal["convert_type"]
    column: ColumnName
    target: Literal["number", "date", "boolean", "text"]


class StandardizeDates(StepBase):
    """Write every date in a column in one format."""

    operation: Literal["standardize_dates"]
    column: ColumnName
    input_format: DateFormatLabel | Literal["auto"] = Field(
        default="auto",
        description=(
            "'auto' tries the column's most common format first, then the others "
            "(day-first before month-first)."
        ),
    )
    output_format: DateFormatLabel = "YYYY-MM-DD"


class MapCategories(StepBase):
    """Replace category labels using a mapping table, e.g. {"M": "Male", "F": "Female"}."""

    operation: Literal["map_categories"]
    column: ColumnName
    mapping: dict[Annotated[str, Field(min_length=1, max_length=1000)], Value] = Field(
        min_length=1, max_length=MAX_MAPPING_ENTRIES
    )
    ignore_case: bool = False

    @model_validator(mode="after")
    def _check(self) -> MapCategories:
        keys = [k.strip() for k in self.mapping]
        if any(k == "" for k in keys):
            raise ValueError("mapping keys cannot be empty")
        if self.ignore_case:
            keys = [k.lower() for k in keys]
        if len(set(keys)) != len(keys):
            raise ValueError("two mapping keys are the same value")
        return self


class RenameDropColumns(StepBase):
    """Rename columns and/or drop columns."""

    operation: Literal["rename_drop_columns"]
    rename: dict[ColumnName, ColumnName] = Field(default_factory=dict, max_length=MAX_COLUMNS_PER_STEP)
    drop: list[ColumnName] = Field(default_factory=list, max_length=MAX_COLUMNS_PER_STEP)

    @model_validator(mode="after")
    def _check(self) -> RenameDropColumns:
        if not self.rename and not self.drop:
            raise ValueError("give at least one column to rename or drop")
        _unique(self.drop, "drop")
        both = sorted(set(self.rename) & set(self.drop))
        if both:
            raise ValueError(f"a column cannot be renamed and dropped: {', '.join(both)}")
        if any(new.strip() != new or not new.strip() for new in self.rename.values()):
            raise ValueError("new column names cannot start or end with spaces")
        return self


Step = Annotated[
    RemoveDuplicates
    | RemoveEmptyRows
    | TrimWhitespace
    | ChangeCase
    | ReplaceValues
    | HandleMissing
    | ConvertType
    | StandardizeDates
    | MapCategories
    | RenameDropColumns,
    Field(discriminator="operation"),
]


# ---------------------------------------------------------------- requests


class PreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="The version the steps were planned for; must be the current one.")
    steps: list[Step] = Field(min_length=1, max_length=MAX_STEPS)


class ApplyRequest(PreviewRequest):
    preview_id: str = Field(min_length=1, max_length=64, description="From the preview of exactly these steps.")
    confirm_data_removal: bool = Field(
        default=False, description="Must be true when a step removes rows, columns or values."
    )
    recommendation_id: UUID | None = Field(
        default=None,
        description="Set when the steps come from a recommendation (A3): they must be exactly its steps "
        "(or those of the chosen alternative), and the recommendation is marked accepted.",
    )
    alternative_index: int | None = Field(
        default=None, ge=0, description="Which alternative of the recommendation; omit for its main steps."
    )


# ---------------------------------------------------------------- previews


class CellChange(BaseModel):
    row_number: int = Field(description="1-based data row in the version the step starts from.")
    column: str
    before: CellValue
    after: CellValue


class RemovedRow(BaseModel):
    row_number: int
    values: dict[str, CellValue]


class ValueProblem(BaseModel):
    row_number: int
    column: str
    value: CellValue
    reason: str


class StepPreview(BaseModel):
    index: int = Field(description="Position in the request, from 0.")
    operation: str
    label: str
    summary: str = Field(description="What the step does to this data, in one sentence.")
    removes_data: bool
    rows_before: int
    rows_after: int
    rows_removed: int
    columns_before: list[str]
    columns_after: list[str]
    columns_added: list[str]
    columns_removed: list[str]
    columns_renamed: dict[str, str]
    cells_changed: int
    changes: list[CellChange] = Field(description="Examples of changed cells (capped).")
    removed_rows: list[RemovedRow] = Field(description="Examples of removed rows (capped).")
    problem_count: int = Field(description="Values the step could not handle; they stay unchanged.")
    problems: list[ValueProblem] = Field(description="Examples of those values (capped).")

    @property
    def changes_anything(self) -> bool:
        return bool(
            self.rows_removed or self.cells_changed or self.columns_added
            or self.columns_removed or self.columns_renamed
        )


class TransformPreview(BaseModel):
    dataset_id: UUID
    version: int = Field(description="The version the preview was made on.")
    result_version: int = Field(description="The version number applying would create (one per step).")
    preview_id: str = Field(description="Send back with /apply; ties the approval to these exact steps and version.")
    removes_data: bool
    changes_anything: bool
    steps: list[StepPreview]


# ---------------------------------------------------------------- applied steps and history


class StepOut(BaseModel):
    id: UUID
    dataset_id: UUID
    from_version: int
    to_version: int
    operation: str
    parameters: dict
    summary: str
    removes_data: bool
    rows_before: int
    rows_after: int
    cells_changed: int
    source: str = Field(description="Who proposed it: 'user', 'rule' (A3) or 'ai' (A4).")
    recommendation_id: UUID | None = None
    approved_by: UUID
    approved_at: datetime


class OperationInfo(BaseModel):
    name: str
    label: str
    description: str
    removes_data: Literal["never", "always", "depends"]
    parameters_schema: dict


class RowsPage(BaseModel):
    version: int
    columns: list[str]
    total_rows: int
    offset: int
    rows: list[dict[str, CellValue]] = Field(description="Each row also has '_row' (1-based row number).")


class ApplyResult(BaseModel):
    dataset: DatasetOut = Field(description="The dataset with its new current version.")
    steps: list[StepOut] = Field(description="The steps just applied, one new version each.")


class DatasetHistory(BaseModel):
    dataset_id: UUID
    file_name: str
    status: str
    current_version: int
    versions: list[DatasetVersionOut]
    steps: list[StepOut]
