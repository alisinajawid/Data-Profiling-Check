"""Recommendations (A3): a finding, the cleaning steps that would address it, and why.

A recommendation is a proposal only. Nothing changes until the user previews the
steps and approves them (A2). Two kinds:

- fix:    one or more registry steps that address the finding. Every step was dry-run
          on the real data before it was offered, so it is valid and changes something.
- review: the finding needs a human decision (for example a total that does not equal
          quantity x price: no operation can know which number is wrong).

Alternatives are other step lists the user may choose instead (for example, removing
rows instead of filling a placeholder). `source` is "rule" for the rule engine (A3) and
"ai" for suggestions written by a model (A5); both have the same shape and pass the same
dry run, and AI ones also pass the guardrail validator (services/ai_guardrails.py).
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.transforms import Step

RecommendationKind = Literal["fix", "review"]
Decision = Literal["pending", "accepted", "rejected"]
RecommendationSource = Literal["rule", "ai"]


class FindingRef(BaseModel):
    """The real finding a recommendation points to."""

    kind: Literal["quality_check", "anomaly", "data_scan"] = Field(
        description="quality_check: a failed check of the report; anomaly: a flagged value; "
        "data_scan: a formatting problem found directly in the data (spaces, case, date formats)."
    )
    id: str = Field(description="e.g. 'uniqueness.key', 'anomaly', 'scan.whitespace'.")
    columns: list[str]
    count: int = Field(ge=0, description="Rows or cells affected (complete, not capped).")
    rows: list[int] = Field(description="First affected row numbers (1-based, header not counted).")
    examples: list[str] = Field(description="Up to 3 short examples in plain language.")


class Alternative(BaseModel):
    label: str
    description: str
    steps: list[Step]
    removes_data: bool = Field(description="Whether these steps remove data (checked by a dry run).")


class AIMeta(BaseModel):
    """Who wrote an AI recommendation. LLM output varies between runs, so every AI result
    names its model and prompt version."""

    provider: str
    model: str
    prompt: str
    prompt_version: int
    run_id: UUID


class BlockReason(BaseModel):
    code: str = Field(description="Guardrail that blocked it, e.g. 'unknown_column', 'invented_value'.")
    message: str


class BlockedSuggestion(BaseModel):
    finding_id: str
    title: str
    reasons: list[BlockReason]


AIRunStatus = Literal["ok", "partial", "all_blocked", "no_suggestions", "unavailable"]


class AIRunOut(BaseModel):
    """The outcome of one request for AI recommendations."""

    id: UUID
    analysis_id: UUID | None
    version: int
    status: AIRunStatus = Field(
        description="ok: all suggestions passed · partial: some were blocked · all_blocked · "
        "no_suggestions: the model proposed nothing · unavailable: no provider answered, "
        "so only the rule-based suggestions are shown."
    )
    provider: str | None
    model: str | None
    prompt: str
    prompt_version: int
    latency_ms: int
    findings_sent: int
    suggested: int
    accepted: int
    blocked: list[BlockedSuggestion]
    message: str | None
    created_at: datetime


class RecommendationOut(BaseModel):
    id: UUID
    dataset_id: UUID
    analysis_id: UUID | None
    version: int = Field(description="The dataset version the recommendation was made for.")
    stale: bool = Field(description="True when the dataset has moved on to a newer version.")
    rule_id: str
    source: RecommendationSource
    kind: RecommendationKind
    title: str
    explanation: str
    risks: list[str]
    finding: FindingRef
    steps: list[Step] = Field(description="Empty for kind 'review'.")
    alternatives: list[Alternative]
    removes_data: bool
    cells_changed: int = Field(description="Cells the steps would change (from the dry run).")
    rows_removed: int = Field(description="Rows the steps would remove (from the dry run).")
    decision: Decision
    created_at: datetime
    decided_at: datetime | None
    ai: AIMeta | None = Field(default=None, description="Set for source 'ai'.")


class RecommendationList(BaseModel):
    dataset_id: UUID
    version: int
    analysis_id: UUID | None
    items: list[RecommendationOut]
    ai_run: AIRunOut | None = Field(
        default=None, description="The newest AI run for this report, if AI suggestions were asked for."
    )


class GenerateRequest(BaseModel):
    analysis_id: UUID | None = Field(
        default=None,
        description="Report to use. Default: the newest report of the current version.",
    )
