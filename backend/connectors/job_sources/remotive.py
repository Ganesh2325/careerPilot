"""Remotive public API: remote jobs, no key.

Docs and terms: https://github.com/remotive-com/remote-jobs-api. Link back to the Remotive URL and name
Remotive as the source; do not forward jobs to other job sites; at most about 4 fetches a day.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from .base import (
    NormalizedJob,
    PermissionStatus,
    SourceMetadata,
    SourcePage,
    SourceQuery,
    SourceResponseInvalid,
    SourceType,
    as_str,
    parse_iso_datetime,
)
from .feed import FeedAdapter

API_URL = "https://remotive.com/api/remote-jobs?category=software-dev"

METADATA = SourceMetadata(
    key="remotive",
    name="Remotive (remote jobs)",
    source_type=SourceType.OFFICIAL_API,
    permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
    access_method="Free public API, no key. Listings are delayed 24 hours and link back to Remotive.",
    docs_url="https://github.com/remotive-com/remote-jobs-api",
    terms_url="https://github.com/remotive-com/remote-jobs-api",
    terms_reviewed_at=date(2026, 12, 31),
    rate_limit_per_minute=2,
)


def parse_job(item: Any) -> NormalizedJob | None:
    if not isinstance(item, dict) or not item.get("id") or not item.get("title") or not item.get("url"):
        return None
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=str(item["id"]),
        title=str(item["title"]).strip(),
        company_name=as_str(item.get("company_name")) or "Unknown company",
        location_text=as_str(item.get("candidate_required_location")) or "Worldwide",
        description_html_or_text=as_str(item.get("description")),
        apply_url=as_str(item.get("url")),
        source_url=as_str(item.get("url")),
        posted_at=parse_iso_datetime(item.get("publication_date")),
        employment_type=as_str(item.get("job_type")) or None,
        raw_compensation_text=as_str(item.get("salary")) or None,
        is_remote=True,
        work_mode_hint="remote",
        raw=item,
    )


class RemotiveAdapter(FeedAdapter):
    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        data = self._get(API_URL)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceResponseInvalid("Remotive returned an unexpected format.")
        return SourcePage([job for item in data["jobs"] if (job := parse_job(item))])
