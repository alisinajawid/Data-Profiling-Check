"""Build the provider chain from settings. Keys are read here and nowhere else."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.llm import demo
from app.llm.gateway import LLMGateway
from app.llm.providers import FakeProvider, LLMProvider, OpenAICompatibleProvider
from app.llm.tracing import DbTracer, NullTracer, Tracer

logger = logging.getLogger("app.llm")

BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "openrouter": "https://openrouter.ai/api/v1",
}


@dataclass(frozen=True)
class ChainEntry:
    name: str
    model: str
    provider: LLMProvider | None  # None when the key is missing
    problem: str | None = None


def chain_entries(settings: Settings, client: httpx.Client | None = None) -> list[ChainEntry]:
    entries = []
    for name in settings.llm_chain:
        if name == "fake":
            entries.append(ChainEntry(name, "fake-1", FakeProvider(script=[], default="", responder=demo.respond)))
        elif name == "ollama":  # local, no key
            model = settings.ollama_model
            provider = OpenAICompatibleProvider(name, settings.ollama_base_url, model, None, client)
            entries.append(ChainEntry(name, model, provider))
        else:
            key = getattr(settings, f"{name}_api_key")
            model = getattr(settings, f"{name}_model")
            if key is None or not key.get_secret_value().strip():
                entries.append(ChainEntry(name, model, None, f"{name.upper()}_API_KEY is not set"))
                continue
            provider = OpenAICompatibleProvider(name, BASE_URLS[name], model, key.get_secret_value().strip(), client)
            entries.append(ChainEntry(name, model, provider))
    return entries


def build_gateway(
    settings: Settings,
    session_factory: sessionmaker[Session] | None = None,
    *,
    tracer: Tracer | None = None,
    only: str | None = None,
) -> tuple[LLMGateway, list[ChainEntry]]:
    entries = chain_entries(settings)
    for entry in entries:
        if entry.provider is None:
            logger.warning("AI provider %s skipped: %s", entry.name, entry.problem)
    providers = [e.provider for e in entries if e.provider is not None and (only is None or e.name == only)]
    if tracer is None:
        tracer = DbTracer(session_factory) if session_factory else NullTracer()
    gateway = LLMGateway(
        providers,
        tracer,
        max_attempts=settings.llm_max_attempts,
        cooldown_s=settings.llm_cooldown_s,
        timeout_s=settings.llm_timeout_s,
        max_tokens=settings.llm_max_tokens,
    )
    return gateway, entries
