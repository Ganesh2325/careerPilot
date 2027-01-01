"""Django-side wiring for the framework-free connectors: settings, HTTP client, registry.

Tests replace ``get_transport`` / ``get_resolver`` (no network) or ``extra_adapters`` (fake sources).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.core.cache import cache

from common.security.url_safety import Resolver, system_resolver
from connectors.http import SafeHttpClient, Transport
from connectors.job_sources.base import JobSourceAdapter
from connectors.job_sources.mcp import SERVERS, McpAdapter
from connectors.job_sources.registry import ALL_METADATA, SourceRegistry, build_registry


def get_transport() -> Transport | None:
    return None  # the default stdlib transport


def get_resolver() -> Resolver:
    return system_resolver


def extra_adapters() -> Sequence[JobSourceAdapter]:
    return ()


# Seconds a response is re-used, per host, to respect each provider's published limits.
FEED_CACHE_SECONDS = {"remotive.com": 6 * 3600, "jobicy.com": 3600}


class CachingHttpClient(SafeHttpClient):
    def get_json(self, url: str) -> Any:
        ttl = FEED_CACHE_SECONDS.get(urlsplit(url).hostname or "")
        if not ttl:
            return super().get_json(url)
        key = "jobfeed:" + hashlib.sha256(url.encode()).hexdigest()
        data = cache.get(key)
        if data is None:
            data = super().get_json(url)
            cache.set(key, data, ttl)
        return data


def mcp_client() -> SafeHttpClient:
    """MCP searches, especially Apify runs, take longer than a feed request."""
    return SafeHttpClient(
        transport=get_transport(),
        resolver=get_resolver(),
        timeout=settings.JOB_SOURCES_MCP_TIMEOUT,
        user_agent=settings.JOB_SOURCES_USER_AGENT,
    )


def http_client() -> SafeHttpClient:
    return CachingHttpClient(
        transport=get_transport(),
        resolver=get_resolver(),
        timeout=settings.JOB_SOURCES_HTTP_TIMEOUT,
        user_agent=settings.JOB_SOURCES_USER_AGENT,
    )


def get_registry() -> SourceRegistry:
    return build_registry(
        http_client(),
        enable_mock=settings.JOB_SOURCES_ENABLE_MOCK,
        adzuna_app_id=settings.ADZUNA_APP_ID,
        adzuna_app_key=settings.ADZUNA_APP_KEY,
        adzuna_country=settings.ADZUNA_COUNTRY,
        enable_feeds=settings.JOB_SOURCES_ENABLE_FEEDS,
        enable_mcp=settings.JOB_SOURCES_ENABLE_MCP,
        mcp_tokens=settings.MCP_TOKENS,
        mcp_client=mcp_client(),
        mcp_max_results=settings.MCP_MAX_RESULTS,
        mcp_sources=tuple(settings.MCP_SOURCES),
        mcp_tool_overrides=tool_overrides(),
        cache=cache,
        extra=extra_adapters(),
    )


def tool_overrides() -> dict[str, tuple[str, ...]]:
    """``MCP_TOOL_OVERRIDES`` entries ("key:tool_name") as the exact search tool names per server."""
    found: dict[str, tuple[str, ...]] = {}
    for entry in settings.MCP_TOOL_OVERRIDES:
        key, _, name = entry.partition(":")
        if key.strip() and name.strip():
            found[key.strip()] = (*found.get(key.strip(), ()), name.strip())
    return found


def inspection_adapter(key: str) -> McpAdapter | None:
    """For listing a server's tools before opting in. It is not registered, so it is never searched."""
    server = next((s for s in SERVERS if s.key == key), None)
    if server is None:
        return None
    return McpAdapter(
        mcp_client(),
        server,
        token=settings.MCP_TOKENS.get(server.token_env, ""),
        tool_override=tool_overrides().get(key, ()),
    )


def source_label(key: str, registry: SourceRegistry | None = None) -> tuple[str, bool]:
    """Display name and mock flag for a source key, including sources that are not enabled."""
    meta = ALL_METADATA.get(key)
    if meta is None and registry is not None:
        meta = next((e.metadata for e in registry.catalog() if e.metadata.key == key), None)
    return (meta.name, meta.is_mock) if meta else (key, False)
