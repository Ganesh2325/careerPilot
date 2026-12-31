"""Tool permission checks happen before any I/O. No database is touched in this module."""

from __future__ import annotations

from typing import Any

import pytest

from apps.agents import tools
from apps.agents.agents import AGENTS
from apps.agents.errors import PermissionDenied
from apps.agents.tools import PERMISSIONS, TOOLS, WORKFLOW_SCOPE, Tool, ToolBox, experience_months


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []
    for name, entry in list(TOOLS.items()):

        def fn(box: Any, _name: str = name, **kwargs: Any) -> str:
            calls.append(_name)
            return "ran"

        monkeypatch.setitem(TOOLS, name, Tool(entry.name, entry.requires, entry.description, fn))
    return calls


def test_ungranted_tool_raises_before_running(spy: list[str]) -> None:
    box = ToolBox(user=object(), workflow=None, granted={"jobs.read"})
    with pytest.raises(PermissionDenied) as info:
        box.call("matches.write", listing_id="x", report={}, search_profile_id=None, profile_version=1)
    assert info.value.code == "permission_denied"
    assert spy == []  # the tool body never ran
    assert box.call("jobs.read", ids=[]) == "ran"
    assert spy == ["jobs.read"]


def test_search_needs_both_permissions(spy: list[str]) -> None:
    box = ToolBox(user=object(), workflow=None, granted={"jobs.search_source"})
    with pytest.raises(PermissionDenied, match=r"jobs\.write"):
        box.call("jobs.search_source", source_key="mock", keywords=[], locations=[], freshness_days=None, max_jobs=1)
    assert spy == []


def test_unknown_tool_is_denied(spy: list[str]) -> None:
    box = ToolBox(user=object(), workflow=None, granted=WORKFLOW_SCOPE)
    with pytest.raises(PermissionDenied) as info:
        box.call("applications.submit")
    assert info.value.code == "unknown_tool"


def test_no_side_effect_tools_exist() -> None:
    forbidden = ("submit", "send", "approve", "preferences.write", "email", "apply")
    for name in [*TOOLS, *PERMISSIONS]:
        assert not any(word in name for word in forbidden), name


def test_agents_hold_least_privilege() -> None:
    for agent in AGENTS.values():
        assert agent.permissions <= WORKFLOW_SCOPE, agent.name
    assert AGENTS["job_discovery"].permissions == {"jobs.search_source", "jobs.write"}
    assert "matches.write" not in AGENTS["qa_review"].permissions
    assert "llm.generate" not in AGENTS["job_discovery"].permissions  # reads external content, no model access
    assert AGENTS["profile_loader"].permissions == {"profile.read_verified"}
    assert AGENTS["resume_tailoring"].permissions == {
        "profile.read_verified",
        "jobs.read",
        "documents.write_draft",
        "llm.generate",
    }
    assert TOOLS["documents.write_draft"].requires == {"documents.write_draft", "profile.read_verified", "jobs.read"}
    assert "documents.write_draft" not in AGENTS["qa_review"].permissions  # QA reads drafts, never writes them


def test_tailoring_tool_is_denied_without_its_permission(spy: list[str]) -> None:
    box = ToolBox(user=object(), workflow=None, granted={"profile.read_verified", "jobs.read", "llm.generate"})
    with pytest.raises(PermissionDenied, match=r"documents\.write_draft"):
        box.call("documents.write_draft", job_id="x")
    assert spy == []


def test_register_rejects_unknown_permissions() -> None:
    with pytest.raises(ValueError, match="Unknown permissions"):
        tools.tool("x.y", requires={"applications.submit"})(lambda box: None)


def test_experience_months_merges_overlaps_and_skips_internships() -> None:
    from datetime import date

    entries = [
        {"start": "2024-01", "end": "2024-12"},
        {"start": "2024-06", "end": "2025-03"},
        {"start": "2023-01", "end": "2023-06", "is_internship": True},
        {"start": "2025-12", "is_current": True},
        {"start": None, "end": "2020"},
    ]
    assert experience_months(entries, today=date(2026, 2, 15)) == 15 + 3
    assert experience_months([], today=date(2026, 1, 1)) is None
