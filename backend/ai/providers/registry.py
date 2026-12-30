"""Build the configured provider from a plain config mapping (Django settings are passed in by apps)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .base import LLMConfigError, LLMProvider
from .gemini import GeminiProvider, Transport
from .mock import MOCK_MODEL, MockProvider

PROVIDERS = ("gemini", "mock")


@dataclass(frozen=True)
class ProviderInfo:
    name: str
    model_fast: str
    model_standard: str
    is_mock: bool
    configured: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "model_fast": self.model_fast,
            "model_standard": self.model_standard,
            "is_mock": self.is_mock,
            "configured": self.configured,
        }


def selected_provider(config: Mapping[str, Any]) -> str:
    """``LLM_PROVIDER`` when set; otherwise gemini when a key is present, else mock."""
    choice = str(config.get("LLM_PROVIDER") or "").strip().lower()
    if not choice:
        return "gemini" if config.get("GEMINI_API_KEY") else "mock"
    if choice not in PROVIDERS:
        raise LLMConfigError(f"Unknown LLM_PROVIDER {choice[:20]!r}.")
    return choice


def describe(config: Mapping[str, Any]) -> ProviderInfo:
    """What would be used, without building a client or making a network call."""
    try:
        name = selected_provider(config)
    except LLMConfigError:
        return ProviderInfo("unknown", "", "", is_mock=False, configured=False)
    if name == "mock":
        return ProviderInfo("mock", MOCK_MODEL, MOCK_MODEL, is_mock=True, configured=False)
    return ProviderInfo(
        "gemini",
        str(config.get("GEMINI_MODEL_FAST") or ""),
        str(config.get("GEMINI_MODEL_STANDARD") or ""),
        is_mock=False,
        configured=bool(config.get("GEMINI_API_KEY")),
    )


def build_provider(config: Mapping[str, Any], *, transport: Transport | None = None) -> LLMProvider:
    name = selected_provider(config)
    if name == "mock":
        return MockProvider()
    return GeminiProvider(
        api_key=str(config.get("GEMINI_API_KEY") or ""),
        model_fast=str(config.get("GEMINI_MODEL_FAST") or ""),
        model_standard=str(config.get("GEMINI_MODEL_STANDARD") or ""),
        transport=transport,
    )
