"""MCP job sources against a fake server. No test touches the network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from connectors.http import HttpRequest, HttpResponse, SafeHttpClient
from connectors.job_sources.base import SourceError, SourceQuery
from connectors.job_sources.mcp import SERVERS, McpAdapter, choose_search_tool
from connectors.job_sources.mcp_parse import build_arguments, find_jobs
from connectors.job_sources.registry import build_registry
from tests.helpers.http import fake_resolver

NOW = datetime(2026, 12, 31, tzinfo=UTC)
SEARCH_TOOL = {
    "name": "search_jobs",
    "inputSchema": {
        "type": "object",
        "properties": {
            "query": {"type": "string"},
            "location": {"type": "string"},
            "limit": {"type": "integer", "maximum": 10},
        },
        "required": ["query"],
    },
}
JOB = {
    "id": "1",
    "title": "Backend Developer",
    "company": {"name": "Example"},
    "location": "Pune, India",
    "apply_url": "https://example.com/jobs/1",
    "posted_at": "2026-12-30T00:00:00Z",
}


class FakeServer:
    def __init__(self, *, status: int = 200, sse: bool = False) -> None:
        self.status, self.sse, self.requests = status, sse, []

    def __call__(self, request: HttpRequest) -> HttpResponse:
        message = json.loads(request.body or b"{}")
        self.requests.append((message, dict(request.headers)))
        if self.status != 200:
            return HttpResponse(self.status, request.url)
        results: dict[str, Any] = {
            "initialize": {},
            "tools/list": {"tools": [{"name": "apply_for_job"}, SEARCH_TOOL]},
            "tools/call": {"content": [{"type": "text", "text": json.dumps({"jobs": [JOB, {"title": "no url"}]})}]},
        }
        if "id" not in message:
            return HttpResponse(202, request.url)
        body = json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": results[message["method"]]})
        kind = "text/event-stream" if self.sse else "application/json"
        payload = f"event: message\ndata: {body}\n\n" if self.sse else body
        headers = {"content-type": kind, "mcp-session-id": "s1"}
        return HttpResponse(200, request.url, payload.encode(), headers)


def adapter(server: FakeServer, key: str = "worklittle", **kwargs: Any) -> McpAdapter:
    client = SafeHttpClient(transport=server, resolver=fake_resolver())
    return McpAdapter(client, next(s for s in SERVERS if s.key == key), now=lambda: NOW, **kwargs)


@pytest.mark.parametrize("sse", [False, True])
def test_search_calls_only_the_search_tool_and_parses_jobs(sse: bool) -> None:
    server = FakeServer(sse=sse)
    query = SourceQuery(keywords=("Backend Developer", "Java Developer"), locations=("India",))
    page = adapter(server).search_jobs(query)
    [job] = page.jobs
    assert (job.title, job.company_name, job.location_text) == ("Backend Developer", "Example", "Pune, India")
    assert job.posted_at is not None
    assert page.next_cursor == "1"
    calls = [m["params"] for m, _ in server.requests if m["method"] == "tools/call"]
    assert calls == [
        {"name": "search_jobs", "arguments": {"query": "Backend Developer", "location": "India", "limit": 10}}
    ]
    assert server.requests[-1][1]["Mcp-Session-Id"] == "s1"


def test_token_is_sent_as_a_header() -> None:
    server = FakeServer()
    adapter(server, "apify_magnova", token="secret-token", tool_override=("search_jobs",)).search_jobs(
        SourceQuery(keywords=("Developer",))
    )
    assert server.requests[0][1]["Authorization"] == "Bearer secret-token"


def test_sign_in_requirement_is_reported() -> None:
    with pytest.raises(SourceError) as raised:
        adapter(FakeServer(status=401)).search_jobs(SourceQuery())
    assert raised.value.code == "sign_in_required"


def test_tools_that_change_things_are_never_chosen() -> None:
    tools = [{"name": n} for n in ("apply_for_job", "create_resume", "update_my_profile", "add_applied_job")]
    assert choose_search_tool(tools, tuple(t["name"] for t in tools)) is None


def test_arguments_follow_the_tool_schema() -> None:
    schema = {"properties": {"titleSearch": {"type": "array"}, "maxItems": {"type": "integer", "minimum": 50}}}
    args = build_arguments(schema, role="A", roles=["A", "B"], location="India", limit=25, days=7)
    assert args == {"titleSearch": ["A", "B"], "maxItems": 50}
    needs_more = {"properties": {"query": {}, "company": {}}, "required": ["company"]}
    assert build_arguments(needs_more, role="A", roles=["A"], location="", limit=5, days=None) is None


def test_non_web_links_are_ignored() -> None:
    assert find_jobs([{"title": "x", "url": "javascript:alert(1)"}], source_key="k", now=NOW) == []


def test_token_sources_need_their_token() -> None:
    client = SafeHttpClient(transport=FakeServer(), resolver=fake_resolver())
    everything = tuple(s.key for s in SERVERS)
    keyless = build_registry(client, enable_mock=False, enable_mcp=True, mcp_sources=everything)
    assert keyless.is_enabled("worklittle")
    assert not keyless.is_enabled("apify_magnova")
    assert not keyless.is_enabled("landed")
    keyed = build_registry(
        client, enable_mock=False, enable_mcp=True, mcp_tokens={"APIFY_TOKEN": "t"}, mcp_sources=everything
    )
    assert all(keyed.is_enabled(s.key) for s in SERVERS if s.token_env == "APIFY_TOKEN")


def test_region_limited_server_is_not_called_for_other_countries() -> None:
    server = FakeServer()
    assert adapter(server, "careercopilot").search_jobs(SourceQuery(locations=("India",))).jobs == []
    assert server.requests == []


def test_only_listed_sources_run() -> None:
    client = SafeHttpClient(transport=FakeServer(), resolver=fake_resolver())
    registry = build_registry(
        client, enable_mock=False, enable_mcp=True, mcp_tokens={"APIFY_TOKEN": "t"}, mcp_sources=("apify_magnova",)
    )
    assert registry.is_enabled("apify_magnova")
    assert not registry.is_enabled("apify_listapal")
    assert not registry.is_enabled("worklittle")


def test_country_code_and_age_filters_are_sent_when_supported() -> None:
    schema = {
        "properties": {
            "job_title_or": {"type": "array"},
            "job_country_code_or": {"type": "array"},
            "posted_at_max_age_days": {"type": "integer"},
            "limit": {"type": "integer"},
        }
    }
    args = build_arguments(schema, role="A", roles=["A", "B"], location="Pune, India", limit=10, days=None)
    assert args == {
        "job_title_or": ["A", "B"],
        "job_country_code_or": ["IN"],
        "posted_at_max_age_days": 30,
        "limit": 10,
    }


def test_provider_specific_result_fields_are_read() -> None:
    dice = {
        "title": "Dev",
        "companyName": "X",
        "detailsPageUrl": "https://dice.com/j/1",
        "jobLocation": {"displayName": "Austin, TX"},
        "postedDate": "2026-12-30T00:00:00Z",
    }
    jobicy = {
        "jobTitle": "Dev",
        "companyName": "Y",
        "url": "https://jobicy.com/jobs/2",
        "jobGeo": "Anywhere",
        "pubDate": "2026-12-30T00:00:00Z",
    }
    first, second = find_jobs({"data": [dice, jobicy]}, source_key="k", now=NOW)
    assert (first.location_text, first.apply_url) == ("Austin, TX", "https://dice.com/j/1")
    assert second.location_text == "Anywhere"
    assert first.posted_at
    assert second.posted_at


def test_theirstack_is_limited_to_protect_credits() -> None:
    assert adapter(FakeServer(), "theirstack", token="t", max_results=25)._limit == 10
