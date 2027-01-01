"""Adapter registry. An adapter whose permission status does not allow use is never enabled.

The check runs when an adapter is registered and again every time one is looked up, so a
status changed at runtime takes effect immediately.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from connectors.http import SafeHttpClient

from . import adzuna, ashby, greenhouse, jobicy, lever, manual, mock, remotive, user_url
from .adzuna import AdzunaAdapter
from .ashby import AshbyAdapter
from .base import JobSourceAdapter, SourceError, SourceMetadata
from .greenhouse import GreenhouseAdapter
from .jobicy import JobicyAdapter
from .lever import LeverAdapter
from .manual import ManualAdapter
from .mcp import SERVERS, Cache, McpAdapter, metadata_for, opt_in_hint
from .mock import MockAdapter
from .remotive import RemotiveAdapter
from .user_url import UserUrlAdapter

# Every source CareerPilot knows about, enabled or not, so stored listings can always be labeled.
ALL_METADATA: dict[str, SourceMetadata] = {
    m.METADATA.key: m.METADATA for m in (remotive, jobicy, adzuna, greenhouse, lever, ashby, user_url, manual, mock)
} | {s.key: metadata_for(s) for s in SERVERS}


class SourceNotPermitted(SourceError):
    default_code = "source_not_permitted"


class UnknownSource(SourceError):
    default_code = "unknown_source"


@dataclass(frozen=True)
class CatalogEntry:
    metadata: SourceMetadata
    available: bool


class SourceRegistry:
    def __init__(self) -> None:
        self._enabled: dict[str, JobSourceAdapter] = {}
        self._known: dict[str, SourceMetadata] = {}

    def register(self, adapter: JobSourceAdapter) -> None:
        """Enable an adapter. Raises SourceNotPermitted if its permission status does not allow use."""
        meta = adapter.get_source_metadata()
        self._known[meta.key] = meta
        if not meta.enableable:
            raise SourceNotPermitted(f"{meta.name} cannot be enabled: permission status is {meta.permission_status}.")
        self._enabled[meta.key] = adapter

    def offer(self, adapter: JobSourceAdapter) -> bool:
        """Register when permitted; otherwise list the source as unavailable. Returns whether it was enabled."""
        try:
            self.register(adapter)
        except SourceNotPermitted:
            return False
        return True

    def unconfigured(self, meta: SourceMetadata) -> None:
        """List a source that needs setup, without enabling it."""
        self._known[meta.key] = meta

    def get(self, key: str) -> JobSourceAdapter:
        adapter = self._enabled.get(key)
        if adapter is None:
            if key in self._known:
                raise SourceNotPermitted(f"{self._known[key].name} is not enabled.")
            raise UnknownSource(f"Unknown job source {key!r}.")
        if not adapter.get_source_metadata().enableable:
            raise SourceNotPermitted(f"{adapter.get_source_metadata().name} is no longer permitted.")
        return adapter

    def is_enabled(self, key: str) -> bool:
        try:
            self.get(key)
        except SourceError:
            return False
        return True

    def enabled(self) -> list[JobSourceAdapter]:
        return [a for a in self._enabled.values() if a.get_source_metadata().enableable]

    def catalog(self) -> list[CatalogEntry]:
        return [CatalogEntry(meta, self.is_enabled(key)) for key, meta in self._known.items()]


def build_registry(
    client: SafeHttpClient,
    *,
    enable_mock: bool,
    adzuna_app_id: str = "",
    adzuna_app_key: str = "",
    adzuna_country: str = "in",
    enable_feeds: bool = True,
    enable_mcp: bool = False,
    mcp_tokens: Mapping[str, str] | None = None,
    mcp_client: SafeHttpClient | None = None,
    mcp_max_results: int = 25,
    mcp_sources: tuple[str, ...] = (),
    mcp_tool_overrides: Mapping[str, tuple[str, ...]] | None = None,
    cache: Cache | None = None,
    extra: Iterable[JobSourceAdapter] = (),
) -> SourceRegistry:
    registry = SourceRegistry()
    if enable_feeds:
        registry.offer(RemotiveAdapter(client))
        registry.offer(JobicyAdapter(client))
        if adzuna_app_id and adzuna_app_key:
            registry.offer(AdzunaAdapter(client, app_id=adzuna_app_id, app_key=adzuna_app_key, country=adzuna_country))
        else:
            registry.unconfigured(adzuna.METADATA)
    for server in SERVERS:
        if not (enable_mcp and server.key in mcp_sources):
            registry.unconfigured(replace(metadata_for(server), setup_hint=opt_in_hint(server.key)))
            continue
        token = (mcp_tokens or {}).get(server.token_env, "")
        if server.token_required and not token:
            registry.unconfigured(metadata_for(server, opted_in=True))
            continue
        registry.offer(
            McpAdapter(
                mcp_client or client,
                server,
                token=token,
                max_results=mcp_max_results,
                cache=cache,
                opted_in=True,
                tool_override=(mcp_tool_overrides or {}).get(server.key, ()),
            )
        )
    ats: list[JobSourceAdapter] = [GreenhouseAdapter(client), LeverAdapter(client), AshbyAdapter(client)]
    for adapter in ats:
        registry.offer(adapter)
    if enable_mock:
        registry.offer(MockAdapter())
    registry.offer(ManualAdapter())
    enabled_ats = {a.key: a for a in ats if registry.is_enabled(a.key)}
    registry.offer(UserUrlAdapter(client, enabled_ats))
    for adapter in extra:
        registry.offer(adapter)
    return registry
