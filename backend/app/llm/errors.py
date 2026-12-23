"""What can go wrong when calling a provider, in a few kinds the gateway can act on."""

from typing import Literal

ErrorKind = Literal[
    "rate_limit",  # free tier quota used up: wait, or use the next provider
    "timeout",  # no answer in time
    "unavailable",  # network problem or provider 5xx
    "auth",  # bad or missing key: retrying cannot help
    "bad_request",  # the provider refused the request (unknown model, no JSON mode, too long)
    "bad_output",  # an answer arrived but is not the JSON we asked for
]

# Kinds worth trying again on the same provider.
RETRYABLE: frozenset[str] = frozenset({"rate_limit", "timeout", "unavailable", "bad_output"})


class ProviderError(Exception):
    """A provider call failed. The message never contains keys or prompt text."""

    def __init__(self, kind: ErrorKind, message: str, *, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.kind: ErrorKind = kind
        self.retry_after_s = retry_after_s

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE
