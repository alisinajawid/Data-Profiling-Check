"""Shared building blocks used by several schemas.

Conventions used across the whole API (see docs/api-contract.md):
- Field names are snake_case in JSON (the same as in Python).
- `row_number` is 1-based and counts data rows only (the header row is not counted),
  so row_number=1 is the first record under the header in the uploaded file.
- `record_id` is the value of the configured identifier column for that row, if one
  was configured. The evaluation uses it to match findings to ground-truth labels.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

# A single cell value as it can appear in JSON. Dates are sent as ISO strings.
CellValue = str | int | float | bool | None


class ColumnType(str, Enum):
    """Basic column types inferred during profiling (Phase 4)."""

    NUMERIC = "numeric"
    TEXT = "text"
    CATEGORICAL = "categorical"
    DATE = "date"
    IDENTIFIER = "identifier"  # "likely ID": mostly unique values, e.g. record_id
    BOOLEAN = "boolean"
    EMPTY = "empty"  # every value is missing


class ErrorBody(BaseModel):
    code: str = Field(description="Stable machine-readable code, e.g. 'file_too_large'.")
    message: str = Field(description="Human-readable explanation shown to the user.")
    details: Any | None = Field(default=None, description="Optional extra context.")
    request_id: str | None = Field(
        default=None, description="Matches the X-Request-ID header and the server logs."
    )


class ErrorResponse(BaseModel):
    """Every error response from the API has this shape: {"error": {...}}."""

    error: ErrorBody
