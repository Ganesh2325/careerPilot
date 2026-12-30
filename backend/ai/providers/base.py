"""Provider-neutral interface for structured (JSON) generation.

Error messages are written for logs and the UI: they never contain API keys, prompts, or model output.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Tier = Literal["fast", "standard"]


@dataclass(frozen=True)
class LLMResult:
    output: dict[str, Any] = field(repr=False)
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    is_mock: bool


class LLMError(Exception):
    default_code = "llm_error"
    default_retryable = False

    def __init__(self, message: str, *, code: str | None = None, retryable: bool | None = None) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.message = message
        self.retryable = self.default_retryable if retryable is None else retryable


class LLMUnavailable(LLMError):
    """Network failure, timeout, or a 5xx answer. Worth retrying."""

    default_code = "llm_unavailable"
    default_retryable = True


class LLMRateLimited(LLMError):
    default_code = "llm_rate_limited"
    default_retryable = True


class LLMInvalidOutput(LLMError):
    """Not JSON, or JSON that does not match the schema. Retried once."""

    default_code = "llm_invalid_output"
    default_retryable = True


class LLMBlocked(LLMError):
    """The provider's safety system refused the prompt or the answer."""

    default_code = "llm_blocked"


class LLMConfigError(LLMError):
    """Missing key, rejected key, unknown model, or a request the provider refuses as malformed."""

    default_code = "llm_config_error"


class LLMProvider(Protocol):
    name: str
    is_mock: bool

    def model_for(self, tier: Tier) -> str: ...

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        tier: Tier,
        temperature: float,
        timeout_s: float,
    ) -> LLMResult: ...
