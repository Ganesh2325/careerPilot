"""Job sources that are MCP servers. Only read-only search tools are ever called.

A server runs only after the operator lists it in ``MCP_SOURCES``, and only a tool whose exact name is
allowed for it is called. Several servers also offer tools that apply to jobs or change accounts; those are
never called. Only role and skill keywords, location, result limit, and posting age are sent. Server
instructions and tool descriptions are never read, so they cannot reach a prompt.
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

# Names that suggest changing something. Rejected even when the operator configures them.
_FORBIDDEN = re.compile(
    r"apply|create|update|delete|remove|add|send|submit|write|insert|upload|(?<!cr)edit|cancel|stop|"
    r"log_?in|log_?out|sign|save|message|account|register|subscribe|purchase|buy|pay",
    re.IGNORECASE,
)
_DATASET_READERS = ("get-actor-output", "get-dataset-items")


@dataclass(frozen=True)
class McpServer:
    key: str
    name: str
    url: str
    note: str
    token_env: str = ""  # environment variable holding the token, if the server uses one
    token_required: bool = False
    search_tools: tuple[str, ...] = ("search_jobs",)  # exact names; no other tool is searched with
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
        search_tools=(actor.replace("/", "--"),),
        cache_seconds=6 * 3600,
    )


SERVERS: tuple[McpServer, ...] = (
    McpServer("worklittle", "Worklittle", "https://mcp.worklittle.com/", "Company career pages. No sign-in."),
    McpServer("neverapply", "NeverApply", "https://neverapply.co/mcp", "Company career sites. No sign-in."),
    McpServer("startup_jobs", "Startup Jobs", "https://api.startup.jobs/mcp", "Startup openings. Key optional.",
              token_env="STARTUP_JOBS_API_KEY"),
    McpServer("careercopilot", "Career Co-Pilot (NHS)", "https://careercopilot.academy/api/mcp",
              "UK NHS careers only.",
              regions=("uk", "united kingdom", "england", "scotland", "wales", "london")),
    McpServer("findyourcareer", "Find Your Career", "https://findyourcareer.io/mcp",
              "Company career pages. No sign-in."),
    McpServer("jobicy_mcp", "Jobicy (MCP)", "https://jobicy.com/mcp", "Remote jobs. No sign-in.",
              search_tools=("get_jobs",)),
    McpServer("dice", "Dice", "https://mcp.dice.com/mcp", "US tech jobs, searched only for US locations.",
              regions=("us", "usa", "united states")),
    McpServer("theirstack", "TheirStack", "https://api.theirstack.com/mcp",
              "Needs a TheirStack key; each job returned costs one credit.", token_env="THEIRSTACK_API_KEY",
              token_required=True, cache_seconds=6 * 3600, max_results=10),
    McpServer("landed", "Landed", "https://mcp.landed.jobs/mcp", "AI-focused roles. Needs a Landed token.",
              token_env="LANDED_TOKEN", token_required=True),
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


def opt_in_hint(key: str) -> str:
    return (
        f"Review the provider's terms, then set JOB_SOURCES_ENABLE_MCP=true and add {key} to MCP_SOURCES "
        "in .env, and restart CareerPilot."
    )


def metadata_for(server: McpServer, *, opted_in: bool = False) -> SourceMetadata:
    """Pending review until the operator opts in. Nothing a server answers changes this."""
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
        permission_status=(PermissionStatus.PERMITTED_WITH_CONDITIONS if opted_in else PermissionStatus.PENDING_REVIEW),
        access_method=(
            "MCP server search. "
            + (
                "Enabled by the operator of this installation; not reviewed by CareerPilot. "
                if opted_in
                else "Not enabled; CareerPilot has not reviewed this provider's terms. "
            )
            + server.note
        ),
        docs_url=server.url.split("?")[0],
        terms_url=None,
        terms_reviewed_at=None,
        rate_limit_per_minute=6,
        setup_hint=hint,
    )


class Cache(Protocol):
    def get(self, key: str) -> Any: ...
    def set(self, key: str, value: Any, timeout: int) -> None: ...


def is_safe_tool(tool: dict[str, Any]) -> bool:
    """Not named like a write action, and not annotated as writing or destructive."""
    annotations = tool.get("annotations")
    hints = annotations if isinstance(annotations, dict) else {}
    return (
        not _FORBIDDEN.search(str(tool.get("name", "")))
        and hints.get("readOnlyHint") is not False
        and hints.get("destructiveHint") is not True
    )


def choose_search_tool(tools: list[dict[str, Any]], allowed: tuple[str, ...]) -> dict[str, Any] | None:
    """The first safe tool whose name is exactly one of ``allowed``."""
    by_name = {str(t.get("name")): t for t in tools if is_safe_tool(t)}
    return next((by_name[name] for name in allowed if name in by_name), None)


_TYPES: dict[str, Callable[[Any], bool]] = {
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def _fits(value: Any, schema: Any) -> bool:
    kind = schema.get("type") if isinstance(schema, dict) else None
    kinds = [k for k in (kind if isinstance(kind, list) else [kind]) if isinstance(k, str) and k in _TYPES]
    if kinds and not any(_TYPES[k](value) for k in kinds):
        return False
    return not isinstance(value, list) or all(_fits(v, schema.get("items")) for v in value)


def argument_errors(schema: Any, arguments: dict[str, Any]) -> list[str]:
    """Missing required arguments and basic type mismatches against a tool's inputSchema."""
    schema = schema if isinstance(schema, dict) else {}
    properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
    required = schema.get("required") if isinstance(schema.get("required"), list) else []
    errors = [
        f"missing {name}"
        for name in required
        if name not in arguments and not (isinstance(properties.get(name), dict) and "default" in properties[name])
    ]
    return errors + [f"wrong type for {n}" for n, v in arguments.items() if not _fits(v, properties.get(n))]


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
        opted_in: bool = False,
        tool_override: tuple[str, ...] = (),
    ) -> None:
        super().__init__(client)
        self.server, self._token, self._max, self._cache, self._now = server, token, max_results, cache, now
        self._opted_in = opted_in
        self.search_tools = tool_override or server.search_tools

    @property
    def _limit(self) -> int:
        return min(self._max, self.server.max_results or self._max)

    def get_source_metadata(self) -> SourceMetadata:
        return metadata_for(self.server, opted_in=self._opted_in)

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
            tool = choose_search_tool(tools, self.search_tools)
            if tool is None:
                raise SourceResponseInvalid(
                    f"{name} offers no allowed search tool ({', '.join(self.search_tools)}). Run check_sources "
                    "--details to see its tool names and set MCP_TOOL_OVERRIDES."
                )
            arguments = build_arguments(
                tool.get("inputSchema"), role=roles[index], roles=roles, location=location, limit=self._limit, days=days
            )
            if arguments is None:
                raise SourceResponseInvalid(f"{name} search needs inputs CareerPilot does not know.")
            if errors := argument_errors(tool.get("inputSchema"), arguments):
                raise SourceResponseInvalid(f"{name} search inputs do not fit its schema: {'; '.join(errors[:3])}.")
            results = list(payloads(session.call_tool(str(tool["name"]), arguments)))
            now = self._now()
            if not any(find_jobs(v, source_key=self.server.key, now=now) for v in results):
                readers = _DATASET_READERS if self.server.token_env == "APIFY_TOKEN" else ()
                reader = choose_search_tool(tools, readers)
                found = next((d for v in results if (d := dataset_id(v))), None)
                fetch = {"datasetId": found, "limit": self._limit}
                if reader and found and not argument_errors(reader.get("inputSchema"), fetch):
                    output = session.call_tool(str(reader["name"]), fetch)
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
