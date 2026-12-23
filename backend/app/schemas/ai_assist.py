"""AI-suggested rules and questions about the data (A7)."""

from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.schemas.analysis_config import AnalysisConfig


class RuleNote(BaseModel):
    rule: str  # e.g. "range: quantity"
    why: str


class RuleDrop(BaseModel):
    rule: str
    reason: str


class RulesResult(BaseModel):
    """Suggested rules, already checked against the table. Nothing runs until the person
    sends `config` to /analyze."""

    status: Literal["ok", "no_rules", "unavailable"]
    config: AnalysisConfig | None = None
    reasons: list[RuleNote] = []
    dropped: list[RuleDrop] = []
    message: str | None = None
    provider: str | None = None
    model: str | None = None


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AskResult(BaseModel):
    status: Literal["ok", "unavailable"]
    answer: str = ""
    message: str | None = None
    provider: str | None = None
    model: str | None = None
