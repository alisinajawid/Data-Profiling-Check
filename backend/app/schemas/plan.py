"""Plain-language plans (A6)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

RequestText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request: RequestText = Field(description="What to do, in everyday words.")


class PlanBlock(BaseModel):
    code: str
    message: str


class PlanResult(BaseModel):
    status: Literal["ok", "blocked", "no_plan", "unavailable"]
    version: int
    steps: list[dict] = Field(default_factory=list, description="Ready to send to /preview.")
    explanation: str = ""
    message: str | None = None
    blocked: list[PlanBlock] = Field(default_factory=list)
    removes_data: bool = False
    recommendation_id: UUID | None = Field(default=None, description="Send with /apply to record the AI as source.")
    provider: str | None = None
    model: str | None = None
