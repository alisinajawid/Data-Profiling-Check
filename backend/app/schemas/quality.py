"""Rule-based quality check results

Each check produces one CheckResult. Each failing value/row becomes an Evidence
item, so the user (and the evaluation) can see exactly what failed and why.
There is deliberately no overall 0–100 score.
"""

from enum import Enum

from pydantic import BaseModel, Field

from app.schemas.common import CellValue


class QualityDimension(str, Enum):
    COMPLETENESS = "completeness"
    UNIQUENESS = "uniqueness"
    VALIDITY = "validity"
    CONSISTENCY = "consistency"


class CheckStatus(str, Enum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"  # e.g. the configured column does not exist in the file


class Evidence(BaseModel):
    row_number: int = Field(ge=1)
    record_id: str | None = None
    column: str | None = None  # None for whole-row checks such as duplicate rows
    value: CellValue = None
    reason: str


class CheckResult(BaseModel):
    check_id: str = Field(description="Stable id, e.g. 'validity.range'.")
    dimension: QualityDimension
    column: str | None = None
    rule: str = Field(description="Plain-language rule, e.g. 'quantity must be between 0 and 1000'.")
    status: CheckStatus
    evaluated_count: int = Field(ge=0, description="Rows or values the check looked at.")
    failed_count: int = Field(ge=0)
    evidence: list[Evidence] = Field(default_factory=list)
    evidence_truncated: bool = Field(
        default=False, description="True when failed_count > len(evidence) (list was capped)."
    )
    message: str | None = None  # e.g. why the check was skipped
