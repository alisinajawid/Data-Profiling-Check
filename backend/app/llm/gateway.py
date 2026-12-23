"""The gateway: every AI task goes through here.

    render prompt -> for each provider in the chain:
                       call (retry rate limits / timeouts / bad JSON, with backoff)
                       validate the answer against the template's output model
                       trace every attempt
                  -> first valid answer wins; if all fail: LLMUnavailable

Callers (A5+) treat LLMUnavailable as "use the rule-based path": the product always works
without AI. A provider that failed all its attempts rests for `cooldown_s` seconds so a
dead free tier does not slow every request.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.errors import AppError, ErrorCode
from app.llm.errors import ProviderError
from app.llm.prompts import PromptTemplate, get_prompt
from app.llm.providers import CompletionRequest, LLMProvider
from app.llm.tracing import NullTracer, TraceEvent, Tracer

logger = logging.getLogger("app.llm")

MAX_RETRY_WAIT_S = 5.0  # never sleep longer than this inside a request
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


@dataclass(frozen=True)
class TraceContext:
    """Who and what a call belongs to (goes into the trace, never into the prompt)."""

    user_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None
    request_id: str | None = None


@dataclass
class LLMResult:
    data: BaseModel
    provider: str
    model: str
    prompt_name: str
    prompt_version: int
    attempts: int  # provider calls made, including failed ones
    fallback_used: bool  # an earlier provider failed, this one answered
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    failures: list[dict[str, Any]] = field(default_factory=list)


def parse_json(text: str, output: type[BaseModel]) -> BaseModel:
    """Models often wrap JSON in ```fences``` or a sentence: take the outermost {...}."""
    cleaned = FENCE.sub("", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ProviderError("bad_output", "The answer contains no JSON object")
    try:
        return output.model_validate(json.loads(cleaned[start : end + 1]))
    except (ValueError, ValidationError) as exc:
        raise ProviderError("bad_output", "The answer is not the JSON that was asked for") from exc


class LLMGateway:
    def __init__(
        self,
        providers: list[LLMProvider],
        tracer: Tracer | None = None,
        *,
        max_attempts: int = 2,
        backoff_s: float = 0.5,
        cooldown_s: float = 60.0,
        timeout_s: float = 30.0,
        max_tokens: int = 1024,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.providers = providers
        self.tracer = tracer or NullTracer()
        self.max_attempts = max(1, max_attempts)
        self.backoff_s = backoff_s
        self.cooldown_s = cooldown_s
        self.timeout_s = timeout_s
        self.max_tokens = max_tokens
        self._clock = clock
        self._sleep = sleep
        self._resting_until: dict[str, float] = {}
        self._lock = threading.Lock()

    # ---- state ---------------------------------------------------------------

    def resting_seconds(self, provider: LLMProvider) -> float:
        with self._lock:
            return max(0.0, self._resting_until.get(provider.name, 0.0) - self._clock())

    def _rest(self, provider: LLMProvider) -> None:
        with self._lock:
            self._resting_until[provider.name] = self._clock() + self.cooldown_s

    def _wake(self, provider: LLMProvider) -> None:
        with self._lock:
            self._resting_until.pop(provider.name, None)

    # ---- the one call path -----------------------------------------------------

    def run(
        self,
        prompt: PromptTemplate | str,
        variables: dict[str, object] | None = None,
        context: TraceContext | None = None,
    ) -> LLMResult:
        template = get_prompt(prompt) if isinstance(prompt, str) else prompt
        context = context or TraceContext()
        messages = template.render(**(variables or {}))
        request = CompletionRequest(
            messages=messages, max_tokens=template.max_tokens or self.max_tokens, timeout_s=self.timeout_s
        )
        request_chars = sum(len(m.content) for m in messages)
        prompt_hash = hashlib.sha256(
            json.dumps([[m.role, m.content] for m in messages], ensure_ascii=False).encode()
        ).hexdigest()
        failures: list[dict[str, Any]] = []
        calls = 0
        started = self._clock()

        for provider in self.providers:
            if self.resting_seconds(provider) > 0:
                failures.append({"provider": provider.name, "kind": "resting"})
                continue
            last_kind = "unavailable"
            for attempt in range(1, self.max_attempts + 1):
                calls += 1
                t0 = self._clock()
                error: ProviderError | None = None
                data = completion = None
                try:
                    completion = provider.complete(request)
                    data = parse_json(completion.text, template.output)
                except ProviderError as exc:
                    error = exc
                latency_ms = int((self._clock() - t0) * 1000)

                def event(status: str, **extra: Any) -> TraceEvent:
                    return TraceEvent(
                        prompt_name=template.name,
                        prompt_version=template.version,
                        prompt_hash=prompt_hash,
                        provider=provider.name,
                        model=completion.model if completion else provider.model,
                        status=status,
                        attempt=attempt,
                        latency_ms=latency_ms,
                        request_chars=request_chars,
                        user_id=context.user_id,
                        dataset_id=context.dataset_id,
                        request_id=context.request_id,
                        **extra,
                    )

                if error is None and data is not None and completion is not None:
                    self._wake(provider)
                    self.tracer.record(
                        event(
                            "ok",
                            response_chars=len(completion.text),
                            fallback=bool(failures),
                            prompt_tokens=completion.prompt_tokens,
                            completion_tokens=completion.completion_tokens,
                        )
                    )
                    return LLMResult(
                        data=data,
                        provider=provider.name,
                        model=completion.model,
                        prompt_name=template.name,
                        prompt_version=template.version,
                        attempts=calls,
                        fallback_used=bool(failures),
                        latency_ms=int((self._clock() - started) * 1000),
                        prompt_tokens=completion.prompt_tokens,
                        completion_tokens=completion.completion_tokens,
                        failures=failures,
                    )

                assert error is not None
                last_kind = error.kind
                self.tracer.record(
                    event(
                        "invalid_output" if error.kind == "bad_output" else "error",
                        error_kind=error.kind,
                        response_chars=len(completion.text) if completion else 0,
                    )
                )
                logger.warning("LLM %s attempt %d failed: %s (%s)", provider.name, attempt, error.kind, error)
                if not error.retryable or attempt == self.max_attempts:
                    break
                self._sleep(self._wait(error, attempt))

            failures.append({"provider": provider.name, "kind": last_kind})
            self._rest(provider)

        configured = bool(self.providers)
        raise AppError(
            ErrorCode.AI_UNAVAILABLE,
            "The AI assistant is not available right now. The rule-based suggestions still work."
            if configured
            else "The AI assistant is not set up on this server.",
            details={"reason": "all_failed" if configured else "not_configured", "attempts": failures},
        )

    def _wait(self, error: ProviderError, attempt: int) -> float:
        if error.retry_after_s is not None:
            return min(error.retry_after_s, MAX_RETRY_WAIT_S)
        if error.kind == "bad_output":
            return 0.0  # a different sample may well be valid: no need to wait
        return min(self.backoff_s * 2 ** (attempt - 1), MAX_RETRY_WAIT_S)
