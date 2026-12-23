"""AI status and a connection test. Everything else AI-related (A5+) builds on the gateway."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Request
from sqlalchemy import select

from app.api.deps import DbDep, UserDep
from app.db.models import LLMCall
from app.llm import PROMPTS, LLMGateway, TraceContext
from app.llm.factory import ChainEntry
from app.schemas.ai import AIStatus, PingResult, PromptInfo, ProviderStatus, UsageSummary
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/ai", tags=["ai"])


def _gateway(request: Request) -> LLMGateway:
    return request.app.state.gateway


@router.get("/status", response_model=AIStatus, summary="Which AI providers are set up, and your recent usage")
def status(request: Request, user: UserDep, db: DbDep) -> AIStatus:
    gateway = _gateway(request)
    entries: list[ChainEntry] = request.app.state.llm_entries
    providers = []
    for entry in entries:
        if entry.provider is None:
            providers.append(
                ProviderStatus(name=entry.name, model=entry.model, state="missing_key", detail=entry.problem)
            )
            continue
        resting = gateway.resting_seconds(entry.provider)
        providers.append(
            ProviderStatus(
                name=entry.name,
                model=entry.model,
                state="resting" if resting > 0 else "ready",
                detail="Failed recently; it is skipped for a short while." if resting > 0 else None,
                resting_seconds=int(resting),
            )
        )
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    rows = db.execute(
        select(LLMCall.provider, LLMCall.status, LLMCall.fallback)
        .where(LLMCall.user_id == user.id, LLMCall.created_at >= since)
    ).all()
    by_provider: dict[str, int] = {}
    for provider, _, _ in rows:
        by_provider[provider] = by_provider.get(provider, 0) + 1
    usage = UsageSummary(
        calls_24h=len(rows),
        errors_24h=sum(1 for _, state, _ in rows if state != "ok"),
        fallbacks_24h=sum(1 for _, state, fb in rows if state == "ok" and fb),
        by_provider=by_provider,
    )
    return AIStatus(
        enabled=any(p.state != "missing_key" for p in providers),
        providers=providers,
        prompts=[PromptInfo(name=p.name, version=p.version) for p in PROMPTS.values()],
        usage=usage,
    )


@router.post(
    "/ping",
    response_model=PingResult,
    responses={503: {"model": ErrorResponse, "description": "ai_unavailable: no provider answered"}},
    summary="Send a tiny test prompt through the provider chain",
)
def ping(request: Request, user: UserDep) -> PingResult:
    """Uses a few tokens of your free quota. Sends no user data."""
    result = _gateway(request).run(
        "ping",
        {"note": "connection test"},
        TraceContext(user_id=user.id, request_id=getattr(request.state, "request_id", None)),
    )
    return PingResult(
        ok=bool(result.data.ok),  # type: ignore[attr-defined]
        provider=result.provider,
        model=result.model,
        fallback_used=result.fallback_used,
        attempts=result.attempts,
        latency_ms=result.latency_ms,
        failures=result.failures,
    )
