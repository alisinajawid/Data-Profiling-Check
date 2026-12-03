"""What the user sends with an upload: the rules to check (request schema).

The upload endpoint (Phase 3) receives a multipart form with two fields:
- `file`: the CSV or Excel file
- `config`: this object as a JSON string (optional; defaults apply when missing)

Rules are explicit on purpose (Phase 1.3): the platform does not guess which
fields are required, which columns must be unique, or what a valid range is.
"""

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ColumnType


class RangeRule(BaseModel):
    """Validity: numeric values in `column` must lie within [min, max]."""

    column: str
    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _check_bounds(self) -> "RangeRule":
        if self.min is None and self.max is None:
            raise ValueError("a range rule needs at least one of 'min' or 'max'")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("'min' must not be greater than 'max'")
        return self


class TypeRule(BaseModel):
    """Validity: every non-missing value in `column` should have this type."""

    column: str
    expected_type: ColumnType


class DateRule(BaseModel):
    """Validity: values in `column` must be parseable dates.

    `format` uses Python strftime codes, e.g. "%Y-%m-%d". If omitted, common
    formats are accepted.
    """

    column: str
    format: str | None = None


class ProductRule(BaseModel):
    """Consistency: total_column ≈ product of factor_columns (within tolerance).

    Example: total = quantity × unit_price, tolerance 0.01.
    """

    name: str = Field(description="Short label shown in the report.")
    total_column: str
    factor_columns: list[str] = Field(min_length=2)
    tolerance: float = Field(default=0.01, ge=0)


class AnomalySettings(BaseModel):
    """Settings for numeric anomaly detection."""

    columns: list[str] | None = Field(
        default=None, description="Numeric columns to scan; None means all numeric columns."
    )
    iqr_multiplier: float = Field(default=1.5, gt=0, description="Fence = Q1/Q3 ∓ k × IQR.")
    use_isolation_forest: bool = False
    isolation_forest_contamination: float = Field(default=0.05, gt=0, le=0.5)
    random_state: int = 42  # fixed so results are reproducible for the evaluation


class AnalysisConfig(BaseModel):
    record_id_column: str | None = Field(
        default=None, description="Column used as record_id in findings, e.g. 'record_id'."
    )
    required_columns: list[str] = Field(default_factory=list)  # completeness
    key_columns: list[str] = Field(default_factory=list)  # uniqueness
    check_duplicate_rows: bool = True  # uniqueness of full rows
    range_rules: list[RangeRule] = Field(default_factory=list)  # validity
    type_rules: list[TypeRule] = Field(default_factory=list)  # validity
    date_rules: list[DateRule] = Field(default_factory=list)  # validity
    consistency_rules: list[ProductRule] = Field(default_factory=list)  # consistency
    anomaly: AnomalySettings = Field(default_factory=AnomalySettings)
    sheet_name: str | None = Field(
        default=None, description="Excel only: sheet to read; None means the first sheet."
    )
