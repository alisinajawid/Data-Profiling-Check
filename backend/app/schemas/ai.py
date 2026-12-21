"""Responses of the AI status and ping endpoints. Keys and prompts never appear here."""

from typing import Literal

from pydantic import BaseModel, Field


class ProviderStatus(BaseModel):
    name: str
    model: str
    state: Literal["ready", "resting", "missing_key"]
    detail: str | None = Field(default=None, description="Why a provider is not ready.")
    resting_seconds: int = 0


class PromptInfo(BaseModel):
    name: str
    version: int


class UsageSummary(BaseModel):
    calls_24h: int
    errors_24h: int
    fallbacks_24h: int
    by_provider: dict[str, int]


class AIStatus(BaseModel):
    enabled: bool = Field(description="True when at least one provider is ready to use.")
    providers: list[ProviderStatus] = Field(description="In order of preference.")
    prompts: list[PromptInfo]
    usage: UsageSummary = Field(description="Your own calls in the last 24 hours.")


class PingResult(BaseModel):
    ok: bool
    provider: str
    model: str
    fallback_used: bool
    attempts: int
    latency_ms: int
    failures: list[dict] = Field(description="Providers that failed before this one answered.")
