"""Django-side wiring for LLM calls: provider from settings, cost estimates, the ledger, and budgets.

``call`` is safe to run in worker threads: it touches no database. ``record`` writes the
AgentExecution and LLMUsage rows afterwards on the calling thread.
Tests replace ``get_provider`` (fake providers) the same way jobs tests replace ``sources.get_transport``.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db.models import Sum
from django.utils import timezone

from ai.prompts import Prompt, combined_hash, request_digest, system_instruction
from ai.providers.base import LLMError, LLMProvider, LLMResult
from ai.providers.registry import ProviderInfo, build_provider, describe
from ai.schemas.contracts import SCHEMAS

from .models import AgentExecution, LLMUsage

logger = logging.getLogger(__name__)
_CONFIG_KEYS = ("LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL_FAST", "GEMINI_MODEL_STANDARD")


def _config() -> dict[str, Any]:
    return {key: getattr(settings, key, "") for key in _CONFIG_KEYS}


def get_provider() -> LLMProvider:
    return build_provider(_config())


def provider_info() -> ProviderInfo:
    return describe(_config())


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal:
    """USD from ``LLM_PRICING_USD_PER_MTOK`` ({"model": {"input": x, "output": y}}); 0 for unknown models."""
    prices = (settings.LLM_PRICING_USD_PER_MTOK or {}).get(model) or {}
    try:
        cost = (Decimal(str(prices.get("input", 0))) * input_tokens) + (
            Decimal(str(prices.get("output", 0))) * output_tokens
        )
    except (ArithmeticError, ValueError):
        return Decimal(0)
    return (cost / Decimal(1_000_000)).quantize(Decimal("0.000001"))


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


@dataclass
class CallRecord:
    """What happened in one LLM call. Holds no prompt text."""

    prompt_name: str
    prompt_hash: str
    request_digest: str
    provider: str
    model: str
    is_mock: bool
    status: str  # succeeded | failed | rejected_by_qa
    error_code: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0


def call(provider: LLMProvider, prompt: Prompt, rendered: str) -> tuple[LLMResult | None, CallRecord, LLMError | None]:
    """One structured call. Never raises for provider errors; the error is returned for the caller."""
    system = system_instruction(prompt)
    schema = SCHEMAS[prompt.schema_name or ""]
    record = CallRecord(
        prompt_name=prompt.ref,
        prompt_hash=combined_hash(prompt),
        request_digest=request_digest(system, rendered),
        provider=provider.name,
        model=provider.model_for(prompt.tier),
        is_mock=provider.is_mock,
        status="failed",
    )
    started = time.monotonic()
    try:
        result = provider.generate_json(
            system=system,
            prompt=rendered,
            schema=schema,
            tier=prompt.tier,
            temperature=prompt.temperature,
            timeout_s=float(settings.LLM_TIMEOUT_S),
        )
    except LLMError as exc:
        record.error_code = exc.code
        record.latency_ms = int((time.monotonic() - started) * 1000)
        return None, record, exc
    except Exception:  # a provider bug must not crash the agent; it falls back like any provider failure
        logger.exception("LLM provider crashed", extra={"prompt": prompt.ref})
        record.error_code = "llm_internal_error"
        record.latency_ms = int((time.monotonic() - started) * 1000)
        return None, record, LLMError("The AI provider failed unexpectedly.", code="llm_internal_error")
    record.status = "succeeded"
    record.model = result.model
    record.input_tokens, record.output_tokens = result.input_tokens, result.output_tokens
    record.latency_ms = result.latency_ms
    return result, record, None


def record(*, user: Any, workflow: Any, task: Any, agent_name: str, records: list[CallRecord]) -> None:
    for r in records:
        AgentExecution.objects.create(
            owner=user,
            task=task,
            workflow=workflow,
            agent_name=agent_name,
            provider=r.provider,
            model=r.model,
            prompt_name=r.prompt_name,
            prompt_hash=r.prompt_hash,
            is_mock=r.is_mock,
            input_tokens=r.input_tokens,
            output_tokens=r.output_tokens,
            latency_ms=r.latency_ms,
            status=r.status,
            error_code=r.error_code,
            request_digest=r.request_digest,
        )
        if r.input_tokens or r.output_tokens or r.status != "failed":
            LLMUsage.objects.create(
                owner=user,
                workflow=workflow,
                task=task,
                agent_name=agent_name,
                provider=r.provider,
                model=r.model,
                is_mock=r.is_mock,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                estimated_cost_usd=estimate_cost(r.model, r.input_tokens, r.output_tokens),
            )


def tokens_used_today(user: Any) -> int:
    start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    totals = (
        LLMUsage.objects.for_user(user)
        .filter(created_at__gte=start)
        .aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"))
    )
    return int(totals["i"] or 0) + int(totals["o"] or 0)
