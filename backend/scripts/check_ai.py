"""Test your AI provider keys, one provider at a time. Prints no keys and no user data.

    python scripts/check_ai.py

Reads backend/.env (LLM_CHAIN, GROQ_API_KEY, ...). For every provider in LLM_CHAIN it
sends a tiny test prompt and prints OK or the reason it failed.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.llm.factory import build_gateway  # noqa: E402
from app.llm.tracing import ListTracer  # noqa: E402

HINTS = {
    "auth": "the key was refused: check it is copied completely and has not expired",
    "rate_limit": "quota used up or too many requests: wait a minute and try again",
    "timeout": "no answer in time: the provider may be busy",
    "unavailable": "the provider could not be reached: check your internet connection",
    "bad_request": "the request was refused: the model name is probably wrong or retired; "
    "check it in the provider's dashboard and set the *_MODEL variable",
    "bad_output": "the model answered, but not with the JSON asked for: try another model",
}


def main() -> int:
    settings = get_settings()
    if not settings.llm_chain:
        print("LLM_CHAIN is empty in backend/.env, so AI is off. Example: LLM_CHAIN=groq,gemini,openrouter")
        return 1
    _, entries = build_gateway(settings)
    ok_count = 0
    for entry in entries:
        label = f"{entry.name:<11} {entry.model}"
        if entry.provider is None:
            print(f"SKIP  {label}\n      {entry.problem}")
            continue
        tracer = ListTracer()
        gateway, _ = build_gateway(settings, tracer=tracer, only=entry.name)
        started = time.monotonic()
        try:
            gateway.run("ping", {"note": "connection test"})
        except Exception:
            kinds = [e.error_kind for e in tracer.events if e.error_kind]
            kind = kinds[-1] if kinds else "unavailable"
            print(f"FAIL  {label}  ({kind})\n      {HINTS.get(kind, 'see the server log')}")
            continue
        ok_count += 1
        print(f"OK    {label}  {int((time.monotonic() - started) * 1000)} ms")
    print(f"\n{ok_count} of {len(entries)} provider(s) working")
    return 0 if ok_count else 1


if __name__ == "__main__":
    sys.exit(main())
