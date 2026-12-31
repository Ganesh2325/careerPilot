"""``python manage.py check_sources``: contact each job source once and report what came back."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from apps.jobs import sources
from connectors.http import HttpClientError
from connectors.job_sources.base import SourceError, SourceQuery
from connectors.job_sources.mcp import McpAdapter
from connectors.job_sources.mcp_client import McpError


class Command(BaseCommand):
    help = "Check that the free job sources can be reached from this machine."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--details", action="store_true", help="Also print each MCP server's tools.")

    def _tools(self, adapter: McpAdapter) -> None:
        try:
            for tool in adapter.open_session().list_tools():
                schema = tool.get("inputSchema") or {}
                inputs = ", ".join(schema.get("properties") or {})
                self.stdout.write(f"              tool {tool['name']} ({inputs})")
        except (McpError, HttpClientError) as exc:
            self.stdout.write(f"              could not list tools: {exc.message}")

    def handle(self, *args: Any, **options: Any) -> None:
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
