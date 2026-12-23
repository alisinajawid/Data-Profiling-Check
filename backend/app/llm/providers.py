"""Providers: the only code that knows how to reach an AI service.

Groq, Google Gemini, OpenRouter and a local Ollama all offer the same
"OpenAI-compatible" chat endpoint, so ONE class covers them; they differ only in
base URL, key and model name, which are configuration. FakeProvider is for tests and
offline development: scripted answers, scripted failures, no network.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx

from app.llm.errors import ProviderError

logger = logging.getLogger("app.llm")


@dataclass(frozen=True)
class ChatMessage:
    role: str  # "system" | "user"
    content: str


@dataclass(frozen=True)
class CompletionRequest:
    messages: list[ChatMessage]
    json_mode: bool = True  # ask for a JSON object
    temperature: float = 0.0  # as repeatable as a model allows
    max_tokens: int = 1024
    timeout_s: float = 30.0


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def complete(self, request: CompletionRequest) -> Completion:
        """Return the model's answer or raise ProviderError."""


class OpenAICompatibleProvider(LLMProvider):
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.name = name
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key  # only ever placed in the Authorization header
        self._client = client or httpx.Client()

    def complete(self, request: CompletionRequest) -> Completion:
        payload: dict = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        try:
            response = self._client.post(self._url, json=payload, headers=headers, timeout=request.timeout_s)
        except httpx.TimeoutException as exc:
            raise ProviderError("timeout", f"{self.name} did not answer in {request.timeout_s:g} s") from exc
        except httpx.HTTPError as exc:
            raise ProviderError("unavailable", f"{self.name} could not be reached ({type(exc).__name__})") from exc
        return self._read(response)

    def _read(self, response: httpx.Response) -> Completion:
        code = response.status_code
        if code in (401, 403):
            raise ProviderError("auth", f"{self.name} refused the key (HTTP {code})")
        if code == 429:
            raise ProviderError("rate_limit", f"{self.name} rate limit reached", retry_after_s=_retry_after(response))
        if code == 408:
            raise ProviderError("timeout", f"{self.name} timed out (HTTP 408)")
        if code >= 500:
            raise ProviderError("unavailable", f"{self.name} is unavailable (HTTP {code})")
        if code >= 400:
            raise ProviderError("bad_request", f"{self.name} rejected the request (HTTP {code})")
        try:
            body = response.json()
            text = body["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError("bad_output", f"{self.name} sent an unexpected response shape") from exc
        if not isinstance(text, str) or not text.strip():
            raise ProviderError("bad_output", f"{self.name} sent an empty answer")
        usage = body.get("usage") or {}
        return Completion(
            text=text,
            model=str(body.get("model") or self.model),
            prompt_tokens=_int(usage.get("prompt_tokens")),
            completion_tokens=_int(usage.get("completion_tokens")),
        )


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return max(0.0, float(response.headers.get("retry-after", "")))
    except ValueError:
        return None


# One item per call: a string (the answer), a ProviderError (raised), or a function of the request.
Scripted = str | ProviderError | Callable[[CompletionRequest], str]


@dataclass
class FakeProvider(LLMProvider):
    """Scripted provider. Items are used in order; when the script is empty, `default` is returned."""

    name: str = "fake"
    model: str = "fake-1"
    script: list[Scripted] = field(default_factory=list)
    default: str = '{"ok": true}'
    calls: list[CompletionRequest] = field(default_factory=list)
    responder: Callable[[CompletionRequest], str] | None = None  # answers when the script is empty

    def complete(self, request: CompletionRequest) -> Completion:
        self.calls.append(request)
        item = self.script.pop(0) if self.script else (self.responder or self.default)
        if isinstance(item, ProviderError):
            raise item
        text = item(request) if callable(item) else item
        size = sum(len(m.content) for m in request.messages)
        return Completion(text=text, model=self.model, prompt_tokens=size // 4, completion_tokens=len(text) // 4)
