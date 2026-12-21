"""Possible numeric anomalies

Kept separate from quality checks on purpose: a rule violation breaks a stated
rule, while an anomaly flag only means "unusual compared with the rest of the
data" and needs human review. It is not proof of an error.
"""

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

ANOMALY_NOTE = "Possible anomalies for review. An unusual value is not necessarily an error."


class AnomalyMethod(str, Enum):
    IQR = "iqr"
    ISOLATION_FOREST = "isolation_forest"


class AnomalyFlag(BaseModel):
    row_number: int = Field(ge=1)
    record_id: str | None = None
    column: str | None = None  # None when a method looks at several columns at once
    value: float | None = None
    reason: str
    lower_bound: float | None = None  # IQR only
    upper_bound: float | None = None  # IQR only
    score: float | None = None  # Isolation Forest only


class AnomalyResult(BaseModel):
    method: AnomalyMethod
    columns_checked: list[str]
    parameters: dict[str, Any] = Field(default_factory=dict)
    flag_count: int = Field(
        default=0, ge=0, description="All flags found; `flags` may be capped (flags_truncated)."
    )
    flags: list[AnomalyFlag] = Field(default_factory=list)
    flags_truncated: bool = False
    note: str = ANOMALY_NOTE
