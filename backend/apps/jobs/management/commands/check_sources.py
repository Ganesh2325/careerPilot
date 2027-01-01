"""``python manage.py check_sources``: contact each job source once and report what came back."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.jobs import sources
from connectors.http import HttpClientError
from connectors.job_sources.base import SourceError, SourceQuery
from connectors.job_sources.mcp import McpAdapter, choose_search_tool
from connectors.job_sources.mcp_client import McpError


def _printable(value: Any) -> str:
    return "".join(c for c in str(value) if c.isprintable())[:300]


class Command(BaseCommand):
    help = "Check that the free job sources can be reached from this machine."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--details", action="store_true", help="Also print each MCP server's tools.")
        parser.add_argument("--inspect", metavar="KEY", help="Only list one MCP server's tools; calls none.")

    def _tools(self, adapter: McpAdapter) -> None:
        try:
            tools = adapter.open_session().list_tools()
        except (McpError, HttpClientError) as exc:
            self.stdout.write(f"              could not list tools: {exc.message}")
            return
        chosen = choose_search_tool(tools, adapter.search_tools)
        for tool in tools:  # names only: descriptions are untrusted and not needed
            schema = tool.get("inputSchema") or {}
            inputs = ", ".join(schema.get("properties") or {})
            mark = " [search tool]" if tool is chosen else ""
            self.stdout.write(f"              tool {_printable(tool['name'])} ({_printable(inputs)}){mark}")
        if chosen is None:
            self.stdout.write(f"              no allowed search tool among: {', '.join(adapter.search_tools)}")

    def handle(self, *args: Any, **options: Any) -> None:
        if key := options.get("inspect"):
            adapter = sources.inspection_adapter(key)
            if adapter is None:
                raise CommandError(f"{key!r} is not an MCP source.")
            self.stdout.write(f"{adapter.server.name}: tools/list only, no tool is called.")
            self._tools(adapter)
            return
        registry = sources.get_registry()
        for entry in registry.catalog():
            meta = entry.metadata
            if meta.requires_board_token or not meta.supports_search or meta.is_mock:
                continue
            if not entry.available:
                self.stdout.write(f"NOT SET UP  {meta.name}: {meta.setup_hint or meta.docs_url}")
                continue
            adapter = registry.get(meta.key)
            if isinstance(adapter, McpAdapter) and adapter.server.regions:
                self.stdout.write(f"SKIPPED     {meta.name}: searched only for matching locations.")
                continue
            if options["details"] and isinstance(adapter, McpAdapter):
                self._tools(adapter)
            try:
                page = adapter.search_jobs(SourceQuery(keywords=("backend developer",)))
            except SourceError as exc:
                self.stdout.write(f"FAILED      {meta.name}: {exc.message} [{exc.code}]")
                continue
            self.stdout.write(f"OK          {meta.name}: {len(page.jobs)} jobs returned")
