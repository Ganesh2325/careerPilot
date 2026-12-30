"""Django-side wiring for the framework-free connectors: settings, HTTP client, registry.

Tests replace ``get_transport`` / ``get_resolver`` (no network) or ``extra_adapters`` (fake sources).
"""

from __future__ import annotations

from collections.abc import Sequence

from django.conf import settings

from common.security.url_safety import Resolver, system_resolver
from connectors.http import SafeHttpClient, Transport
from connectors.job_sources.base import JobSourceAdapter
from connectors.job_sources.registry import ALL_METADATA, SourceRegistry, build_registry


def get_transport() -> Transport | None:
    return None  # the default stdlib transport


def get_resolver() -> Resolver:
    return system_resolver


def extra_adapters() -> Sequence[JobSourceAdapter]:
    return ()


def http_client() -> SafeHttpClient:
    return SafeHttpClient(
        transport=get_transport(),
        resolver=get_resolver(),
        timeout=settings.JOB_SOURCES_HTTP_TIMEOUT,
        user_agent=settings.JOB_SOURCES_USER_AGENT,
    )


def get_registry() -> SourceRegistry:
    return build_registry(http_client(), enable_mock=settings.JOB_SOURCES_ENABLE_MOCK, extra=extra_adapters())


def source_label(key: str, registry: SourceRegistry | None = None) -> tuple[str, bool]:
    """Display name and mock flag for a source key, including sources that are not enabled."""
    meta = ALL_METADATA.get(key)
    if meta is None and registry is not None:
        meta = next((e.metadata for e in registry.catalog() if e.metadata.key == key), None)
    return (meta.name, meta.is_mock) if meta else (key, False)
