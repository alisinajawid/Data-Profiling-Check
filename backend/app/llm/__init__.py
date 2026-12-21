"""LLM provider layer (A4): one call path for every AI task.

    prompt template -> gateway -> provider chain (retry, validate, fall back) -> trace

Nothing outside this package talks to an AI service. Later steps (A5 recommendations,
A6 plans, A7 rule suggestions) only name a prompt template and pass variables.
"""

from app.llm.errors import ErrorKind, ProviderError
from app.llm.gateway import LLMGateway, LLMResult, TraceContext
from app.llm.prompts import PROMPTS, PromptError, PromptTemplate, get_prompt

__all__ = [
    "PROMPTS",
    "ErrorKind",
    "LLMGateway",
    "LLMResult",
    "PromptError",
    "PromptTemplate",
    "ProviderError",
    "TraceContext",
    "get_prompt",
]
