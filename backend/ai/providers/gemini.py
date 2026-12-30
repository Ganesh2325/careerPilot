"""Gemini Developer API adapter: ``models.generateContent`` over REST with structured JSON output.

Request and response shapes follow the official Google Gen AI SDK source
(googleapis/python-genai ``models.py`` and ``_api_client.py``, read 2026-12-30; ai.google.dev returned
HTTP 403 to the build environment):

- ``POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent``
- API key in the ``x-goog-api-key`` header, never in the URL.
- Body: ``systemInstruction``, ``contents``, ``generationConfig`` with ``temperature``,
  ``responseMimeType: application/json`` and ``responseJsonSchema`` (standard JSON Schema).
- Response: ``candidates[0].content.parts[].text``, ``candidates[0].finishReason``,
  ``promptFeedback.blockReason``, ``usageMetadata.promptTokenCount`` / ``candidatesTokenCount`` /
  ``thoughtsTokenCount`` (thinking tokens are billed as output).

The host is fixed. Model names come from configuration and are checked against a strict pattern
so they cannot change the URL path.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ai.schemas.validate import provider_schema, validate

from .base import (
    LLMBlocked,
    LLMConfigError,
    LLMError,
    LLMInvalidOutput,
    LLMRateLimited,
    LLMResult,
    LLMUnavailable,
    Tier,
)

API_HOST = "https://generativelanguage.googleapis.com"
API_VERSION = "v1beta"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,79}$")
# Finish reasons that mean the provider withheld the answer for policy reasons (types.FinishReason).
_BLOCK_FINISH = frozenset(
    {"SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "RECITATION", "IMAGE_SAFETY", "MODEL_ARMOR"}
)


@dataclass(frozen=True)
class HttpRequest:
    url: str
    headers: dict[str, str] = field(repr=False)
    body: bytes = field(repr=False)
    timeout_s: float


@dataclass(frozen=True)
class HttpResponse:
    status: int
    body: bytes = field(repr=False)


Transport = Callable[[HttpRequest], HttpResponse]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # the API never redirects; refuse rather than follow


def urllib_transport(request: HttpRequest) -> HttpResponse:
    """Standard-library HTTPS POST. Network failures raise LLMUnavailable without echoing the request."""
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(request.url, data=request.body, headers=request.headers, method="POST")  # noqa: S310 - fixed https host
    try:
        with opener.open(req, timeout=request.timeout_s) as resp:
            return HttpResponse(status=resp.status, body=resp.read(MAX_RESPONSE_BYTES + 1))
    except urllib.error.HTTPError as exc:
        return HttpResponse(status=exc.code, body=exc.read(MAX_RESPONSE_BYTES + 1) if exc.fp else b"")
    except TimeoutError as exc:
        raise LLMUnavailable("The AI provider did not answer in time.", code="llm_timeout") from exc
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise LLMUnavailable(f"The AI provider could not be reached ({type(reason).__name__}).") from exc


def _error_status(body: bytes) -> str:
    """Google's canonical status (e.g. RESOURCE_EXHAUSTED). The free-text message is not used."""
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        return ""
    status = data.get("error", {}).get("status") if isinstance(data, dict) else None
    return status if isinstance(status, str) and re.fullmatch(r"[A-Z_]{1,40}", status) else ""


class GeminiProvider:
    name = "gemini"
    is_mock = False

    def __init__(
        self,
        *,
        api_key: str,
        model_fast: str,
        model_standard: str,
        transport: Transport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not api_key:
            raise LLMConfigError("GEMINI_API_KEY is not set.")
        for model in (model_fast, model_standard):
            if not _MODEL_RE.fullmatch(model):
                raise LLMConfigError("A configured Gemini model name is not valid.")
        self._api_key = api_key
        self._models: dict[str, str] = {"fast": model_fast, "standard": model_standard}
        self._transport = transport or urllib_transport
        self._clock = clock

    def __repr__(self) -> str:
        return f"GeminiProvider(models={self._models!r})"

    def model_for(self, tier: Tier) -> str:
        return self._models[tier]

    def build_request(
        self, *, system: str, prompt: str, schema: dict[str, Any], tier: Tier, temperature: float, timeout_s: float
    ) -> HttpRequest:
        model = self.model_for(tier)
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "responseMimeType": "application/json",
                "responseJsonSchema": provider_schema(schema),
            },
        }
        return HttpRequest(
            url=f"{API_HOST}/{API_VERSION}/models/{model}:generateContent",
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "x-goog-api-key": self._api_key,
            },
            body=json.dumps(body).encode("utf-8"),
            timeout_s=timeout_s,
        )

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        tier: Tier,
        temperature: float,
        timeout_s: float,
    ) -> LLMResult:
        request = self.build_request(
            system=system, prompt=prompt, schema=schema, tier=tier, temperature=temperature, timeout_s=timeout_s
        )
        started = self._clock()
        try:
            response = self._transport(request)
        except LLMError as exc:
            raise self._scrubbed(exc) from None
        except Exception as exc:  # a transport bug must not leak the request
            raise LLMUnavailable(f"The AI provider request failed ({type(exc).__name__}).") from None
        latency_ms = int((self._clock() - started) * 1000)
        self._raise_for_status(response)
        return self._parse(response.body, schema, model=self.model_for(tier), latency_ms=latency_ms)

    def _scrubbed(self, exc: LLMError) -> LLMError:
        if self._api_key and self._api_key in exc.message:
            return type(exc)(exc.message.replace(self._api_key, "[REDACTED]"), code=exc.code, retryable=exc.retryable)
        return exc

    @staticmethod
    def _raise_for_status(response: HttpResponse) -> None:
        if response.status == 200:
            return
        status = _error_status(response.body)
        label = f"HTTP {response.status}{' ' + status if status else ''}"
        if response.status == 429:
            raise LLMRateLimited(f"The AI provider rate limit was reached ({label}).")
        if response.status >= 500:
            raise LLMUnavailable(f"The AI provider had a server error ({label}).")
        if response.status in {401, 403}:
            raise LLMConfigError(f"The AI provider rejected the credentials ({label}).")
        if response.status == 404:
            raise LLMConfigError(f"The configured model was not found ({label}).")
        raise LLMConfigError(f"The AI provider refused the request ({label}).")

    def _parse(self, raw: bytes, schema: dict[str, Any], *, model: str, latency_ms: int) -> LLMResult:
        if len(raw) > MAX_RESPONSE_BYTES:
            raise LLMInvalidOutput("The AI provider response was too large.")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise LLMInvalidOutput("The AI provider response was not JSON.") from None
        if not isinstance(data, dict):
            raise LLMInvalidOutput("The AI provider response had an unexpected shape.")
        feedback = data.get("promptFeedback") or {}
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise LLMBlocked(f"The AI provider blocked the prompt ({str(feedback['blockReason'])[:40]}).")
        candidates = data.get("candidates") or []
        if not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
            raise LLMInvalidOutput("The AI provider returned no answer.")
        candidate = candidates[0]
        finish = str(candidate.get("finishReason") or "")
        if finish in _BLOCK_FINISH:
            raise LLMBlocked(f"The AI provider withheld the answer ({finish}).")
        if finish == "MAX_TOKENS":
            raise LLMInvalidOutput("The AI answer was cut off before it was complete.")
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(
            p["text"] for p in parts if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought")
        )
        try:
            output = json.loads(text)
        except ValueError:
            raise LLMInvalidOutput("The AI answer was not valid JSON.") from None
        if not isinstance(output, dict):
            raise LLMInvalidOutput("The AI answer was not a JSON object.")
        errors = validate(output, schema)
        if errors:
            raise LLMInvalidOutput(f"The AI answer did not match the schema: {'; '.join(errors[:3])}")
        usage = data.get("usageMetadata") or {}
        usage = usage if isinstance(usage, dict) else {}

        def count(name: str) -> int:
            value = usage.get(name)
            return value if isinstance(value, int) and value >= 0 else 0

        return LLMResult(
            output=output,
            provider=self.name,
            model=model,  # the configured name, so the pricing table and ledger use one key
            input_tokens=count("promptTokenCount"),
            output_tokens=count("candidatesTokenCount") + count("thoughtsTokenCount"),
            latency_ms=latency_ms,
            is_mock=False,
        )
