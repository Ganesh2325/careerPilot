"""Job sources that are MCP servers. Only read-only search tools are ever called.

Several servers also offer tools that apply to jobs or change accounts; those are never called, and only
the role, location, result limit, and posting age are sent. No resume or profile data leaves CareerPilot.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from connectors.http import HttpClientError, SafeHttpClient

from .base import (
    NormalizedJob,
    PermissionStatus,
    SourceError,
    SourceMetadata,
    SourcePage,
    SourceQuery,
    SourceRateLimited,
    SourceResponseInvalid,
    SourceType,
    SourceUnavailable,
    source_error_from_http,
)
from .feed import FeedAdapter
from .mcp_client import McpError, McpSession
from .mcp_parse import build_arguments, dataset_id, find_jobs, payloads

_FORBIDDEN = re.compile(r"apply|create|update|delete|remove|add|send|stop|logout|sign|save|message", re.IGNORECASE)
_HELPERS = re.compile(r"docs|details|profile|application|compan|market|store|dataset|output|run", re.IGNORECASE)


@dataclass(frozen=True)
class McpServer:
    key: str
    name: str
    url: str
    note: str
    token_env: str = ""  # environment variable holding the token, if the server uses one
    token_required: bool = False
    tool_hint: str = ""  # preferred tool name fragment
    cache_seconds: int = 3600
    max_results: int = 0  # 0 uses the global limit
    regions: tuple[str, ...] = ()  # only searched when a wanted location names one of these


def _apify(key: str, name: str, actor: str, url: str = "") -> McpServer:
    return McpServer(
        key=key,
        name=name,
        url=url or f"https://mcp.apify.com/?tools={actor}",
        note="Runs an Apify actor. Each search uses credits from your Apify account.",
        token_env="APIFY_TOKEN",
        token_required=True,
        tool_hint=actor.split("/")[-1],
        cache_seconds=6 * 3600,
    )


SERVERS: tuple[McpServer, ...] = (
    McpServer("worklittle", "Worklittle", "https://mcp.worklittle.com/", "Company career pages. No sign-in.",
              tool_hint="search_jobs"),
    McpServer("neverapply", "NeverApply", "https://neverapply.co/mcp", "Company career sites. No sign-in.",
              tool_hint="search_jobs"),
    McpServer("startup_jobs", "Startup Jobs", "https://api.startup.jobs/mcp", "Startup openings. Key optional.",
              token_env="STARTUP_JOBS_API_KEY", tool_hint="search"),
    McpServer("careercopilot", "Career Co-Pilot (NHS)", "https://careercopilot.academy/api/mcp",
              "UK NHS careers only.", tool_hint="search",
              regions=("uk", "united kingdom", "england", "scotland", "wales", "london")),
    McpServer("findyourcareer", "Find Your Career", "https://findyourcareer.io/mcp",
              "Company career pages. No sign-in.", tool_hint="search_jobs"),
    McpServer("jobicy_mcp", "Jobicy (MCP)", "https://jobicy.com/mcp", "Remote jobs. No sign-in.",
              tool_hint="get_jobs"),
    McpServer("dice", "Dice", "https://mcp.dice.com/mcp", "US tech jobs, searched only for US locations.",
              tool_hint="search_jobs", regions=("us", "usa", "united states")),
    McpServer("theirstack", "TheirStack", "https://api.theirstack.com/mcp",
              "Needs a TheirStack key; each job returned costs one credit.", token_env="THEIRSTACK_API_KEY",
              token_required=True, tool_hint="search_jobs", cache_seconds=6 * 3600, max_results=10),
    McpServer("landed", "Landed", "https://mcp.landed.jobs/mcp", "AI-focused roles. Needs a Landed token.",
              token_env="LANDED_TOKEN", token_required=True, tool_hint="search"),
    _apify("apify_live_career", "Apify: live career page jobs", "conserving_celerytop/live-career-page-jobs-api"),
    _apify("apify_tech_search", "Apify: tech jobs search", "conserving_celerytop/tech-jobs-search"),
    _apify("apify_data_daemon", "Apify: career site scraper", "data_daemon/career-site-jobs-scraper"),
    _apify("apify_magnova", "Apify: magnova career site jobs", "magnova/career-site-jobs"),
    _apify("apify_nswk", "Apify: nswk career site jobs", "career-site-jobs",
           url="https://nswk-api--career-site-jobs-mcp.apify.actor/mcp"),
    _apify("apify_ats_scraper", "Apify: ATS jobs scraper", "glitchbound/ats-jobs-scraper"),
    _apify("apify_workday", "Apify: Workday jobs", "glitchbound/workday-jobs-scraper"),
    _apify("apify_ats_search", "Apify: ATS jobs search", "glitchbound/ats-jobs-search"),
    _apify("apify_abhinav", "Apify: abhinavsharma company careers", "abhinavsharma-data/company-career-jobs"),
    _apify("apify_company_career", "Apify: company career jobs", "gleaming_carp/company-career-jobs"),
    _apify("apify_listapal", "Apify: listapal career pages", "listapal/career-page-jobs-scraper"),
    _apify("apify_automationnation", "Apify: automationnation jobs", "automationnation/career-site-jobs-api"),
)  # fmt: skip


def metadata_for(server: McpServer) -> SourceMetadata:
    hint = None
    if server.token_required:
        pages = {
            "APIFY_TOKEN": "https://console.apify.com/settings/integrations",
            "THEIRSTACK_API_KEY": "https://app.theirstack.com/settings/api-key",
        }
        where = pages.get(server.token_env, server.url)
        hint = f"Add {server.token_env} to .env and restart CareerPilot. Get the token at {where}"
    return SourceMetadata(
        key=server.key,
        name=server.name,
        source_type=SourceType.PARTNER,
        permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
        access_method=f"MCP server search. {server.note}",
        docs_url=server.url.split("?")[0],
        terms_url=None,
        terms_reviewed_at=None,
        rate_limit_per_minute=6,
        setup_hint=hint,
    )


class Cache(Protocol):
    def get(self, key: str) -> Any: ...
    def set(self, key: str, value: Any, timeout: int) -> None: ...


def choose_search_tool(tools: list[dict[str, Any]], hint: str) -> dict[str, Any] | None:
    """The search tool: the hinted name first, then anything that reads like a job search."""
    safe = [t for t in tools if not _FORBIDDEN.search(str(t["name"]))]
    normal = re.sub(r"[^a-z]", "", hint.lower())
    hinted = [t for t in safe if normal and normal in re.sub(r"[^a-z]", "", str(t["name"]).lower())]
    searches = [t for t in safe if re.search("search|find|job|career", str(t["name"]), re.IGNORECASE)]
    ranked = [*hinted, *[t for t in searches if not _HELPERS.search(str(t["name"]))]]
    return ranked[0] if ranked else None


class McpAdapter(FeedAdapter):
    def __init__(
        self,
        client: SafeHttpClient,
        server: McpServer,
        *,
        token: str = "",
        max_results: int = 25,
        cache: Cache | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        super().__init__(client)
        self.server, self._token, self._max, self._cache, self._now = server, token, max_results, cache, now

    @property
    def _limit(self) -> int:
        return min(self._max, self.server.max_results or self._max)

    def get_source_metadata(self) -> SourceMetadata:
        return metadata_for(self.server)

    def open_session(self) -> McpSession:
        session = McpSession(self._client, self.server.url, token=self._token)
        session.open()
        return session

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        wanted = " ".join(query.locations).lower()
        if self.server.regions and not any(re.search(rf"\b{r}\b", wanted) for r in self.server.regions):
            return SourcePage([])  # this server cannot have relevant results, so it is not called
        roles = list(query.keywords[:3]) or ["software developer"]
        index = int(cursor) if cursor and cursor.isdigit() else 0
        location = query.locations[0] if query.locations else ""
        request = json.dumps([self.server.key, roles, index, location, query.freshness_days])
        cache_key = "mcp:" + hashlib.sha256(request.encode()).hexdigest()
        cached = self._cache.get(cache_key) if self._cache else None
        if cached is None:
            cached = self._search(roles, index, location, query.freshness_days)
            if self._cache:
                self._cache.set(cache_key, cached, self.server.cache_seconds)
        results, more = cached
        jobs: list[NormalizedJob] = []
        for value in results:
            jobs = find_jobs(value, source_key=self.server.key, now=self._now())
            if jobs:
                break
        return SourcePage(jobs, str(index + 1) if more else None)

    def _search(self, roles: list[str], index: int, location: str, days: int | None) -> tuple[list[Any], bool]:
        name = self.server.name
        try:
            session = self.open_session()
            tools = session.list_tools()
            tool = choose_search_tool(tools, self.server.tool_hint)
            if tool is None:
                raise SourceResponseInvalid(f"{name} offers no job search tool.")
            arguments = build_arguments(
                tool.get("inputSchema"), role=roles[index], roles=roles, location=location, limit=self._limit, days=days
            )
            if arguments is None:
                raise SourceResponseInvalid(f"{name} search needs inputs CareerPilot does not know.")
            results = list(payloads(session.call_tool(str(tool["name"]), arguments)))
            now = self._now()
            if not any(find_jobs(v, source_key=self.server.key, now=now) for v in results):
                reader = next((t for t in tools if t["name"] in ("get-actor-output", "get-dataset-items")), None)
                found = next((d for v in results if (d := dataset_id(v))), None)
                if reader and found:
                    output = session.call_tool(str(reader["name"]), {"datasetId": found, "limit": self._limit})
                    results = list(payloads(output))
        except McpError as exc:
            if exc.code == "rate_limited":
                raise SourceRateLimited(f"{name} asked us to slow down.") from exc
            if exc.code == "sign_in_required":
                raise SourceError(f"{name} asks for sign-in or a valid token.", code="sign_in_required") from exc
            if exc.status and exc.status >= 500:
                raise SourceUnavailable(f"{name} returned a server error.") from exc
            raise SourceResponseInvalid(f"{name}: {exc.message}") from exc
        except HttpClientError as exc:
            raise source_error_from_http(exc, source_name=name) from exc
        # One call per role for single-value inputs; list inputs already sent every role.
        single = isinstance(next(iter(arguments.values())), str)
        return results, single and index + 1 < len(roles)
