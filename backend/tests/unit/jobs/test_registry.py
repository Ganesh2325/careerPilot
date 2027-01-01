from __future__ import annotations

from dataclasses import replace

import pytest

from connectors.http import SafeHttpClient
from connectors.job_sources import mock
from connectors.job_sources.base import PermissionStatus, SourceMetadata
from connectors.job_sources.mcp import SERVERS
from connectors.job_sources.mock import MockAdapter
from connectors.job_sources.registry import SourceNotPermitted, SourceRegistry, UnknownSource, build_registry
from tests.helpers.http import FakeTransport, fake_resolver


class _Adapter(MockAdapter):
    def __init__(self, status: PermissionStatus) -> None:
        super().__init__()
        self.meta = replace(mock.METADATA, key=f"test_{status}", permission_status=status)

    def get_source_metadata(self) -> SourceMetadata:
        return self.meta


@pytest.mark.parametrize("status", [PermissionStatus.PENDING_REVIEW, PermissionStatus.NOT_PERMITTED])
def test_register_refuses_adapters_without_permission(status: PermissionStatus) -> None:
    registry = SourceRegistry()
    with pytest.raises(SourceNotPermitted):
        registry.register(_Adapter(status))
    assert registry.enabled() == []
    assert [(e.metadata.key, e.available) for e in registry.catalog()] == [(f"test_{status}", False)]
    with pytest.raises(SourceNotPermitted):
        registry.get(f"test_{status}")


@pytest.mark.parametrize("status", [PermissionStatus.PERMITTED, PermissionStatus.PERMITTED_WITH_CONDITIONS])
def test_register_accepts_permitted_adapters(status: PermissionStatus) -> None:
    registry = SourceRegistry()
    adapter = _Adapter(status)
    registry.register(adapter)
    assert registry.get(adapter.key) is adapter


def test_permission_is_checked_again_at_lookup_time() -> None:
    registry = SourceRegistry()
    adapter = _Adapter(PermissionStatus.PERMITTED)
    registry.register(adapter)
    adapter.meta = replace(adapter.meta, permission_status=PermissionStatus.NOT_PERMITTED)
    with pytest.raises(SourceNotPermitted):
        registry.get(adapter.key)
    assert registry.enabled() == []


def test_unknown_source() -> None:
    with pytest.raises(UnknownSource):
        SourceRegistry().get("nope")


def test_default_registry() -> None:
    client = SafeHttpClient(transport=FakeTransport(), resolver=fake_resolver())
    registry = build_registry(client, enable_mock=False)
    available = {e.metadata.key: e.available for e in registry.catalog()}
    feeds = {"remotive": True, "jobicy": True, "adzuna": False} | {s.key: False for s in SERVERS}
    assert available == {**feeds, "greenhouse": True, "lever": True, "ashby": False, "manual": True, "user_url": True}
    assert "mock" in {e.metadata.key for e in build_registry(client, enable_mock=True).catalog()}
