"""``python manage.py check_sources``: contact each job source once and report what came back."""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand

from apps.jobs import sources
from connectors.job_sources.base import SourceError, SourceQuery


class Command(BaseCommand):
    help = "Check that the free job sources can be reached from this machine."

    def handle(self, *args: Any, **options: Any) -> None:
        registry = sources.get_registry()
        for entry in registry.catalog():
            meta = entry.metadata
            if meta.requires_board_token or not meta.supports_search or meta.is_mock:
                continue
            if not entry.available:
                self.stdout.write(f"NOT SET UP  {meta.name}: see {meta.docs_url}")
                continue
            try:
                page = registry.get(meta.key).search_jobs(SourceQuery(keywords=("backend developer",)))
            except SourceError as exc:
                self.stdout.write(f"FAILED      {meta.name}: {exc.message} [{exc.code}]")
                continue
            self.stdout.write(f"OK          {meta.name}: {len(page.jobs)} jobs returned")
