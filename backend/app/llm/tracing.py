"""Tracing: one record per provider attempt.

What is stored: which prompt (name, version, a hash), which provider and model, how it
ended, how long it took, token counts and sizes. What is NOT stored: the prompt text
or the answer, because they may contain the user's data. The hash lets an evaluation
run tell that two calls used the identical prompt.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import LLMCall

logger = logging.getLogger("app.llm")


@dataclass(frozen=True)
class TraceEvent:
    prompt_name: str
    prompt_version: int
    prompt_hash: str
    provider: str
    model: str
    status: str  # "ok" | "error" | "invalid_output"
    attempt: int
    latency_ms: int
    request_chars: int
    response_chars: int = 0
    error_kind: str | None = None
    fallback: bool = False  # an earlier provider had already failed in this run
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    user_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None
    request_id: str | None = None


class Tracer(Protocol):
    def record(self, event: TraceEvent) -> None: ...


class NullTracer:
    def record(self, event: TraceEvent) -> None:
        pass


class ListTracer:
    """Keeps events in memory (tests, the check script)."""

    def __init__(self) -> None:
        self.events: list[TraceEvent] = []

    def record(self, event: TraceEvent) -> None:
        self.events.append(event)


class DbTracer:
    """Writes events to the llm_calls table. A tracing failure must never fail the request."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def record(self, event: TraceEvent) -> None:
        try:
            with self._session_factory() as db:
                db.add(LLMCall(**{k: v for k, v in event.__dict__.items()}))
                db.commit()
        except Exception:
            logger.exception("Could not save an LLM trace record")
