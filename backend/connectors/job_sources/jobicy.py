"""Jobicy public API: remote jobs from the last seven days, no key.

Docs and fair use: https://github.com/Jobicy/remote-jobs-api. Keep Jobicy as the source and keep its URL;
do not start a new sync more often than once an hour.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import urlencode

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

API_URL = "https://jobicy.com/api/jobs"

METADATA = SourceMetadata(
    key="jobicy",
    name="Jobicy (remote jobs)",
    source_type=SourceType.OFFICIAL_API,
    permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
    access_method="Free public API, no key. Covers the last seven days and links back to Jobicy.",
    docs_url="https://github.com/Jobicy/remote-jobs-api",
    terms_url="https://github.com/Jobicy/remote-jobs-api#fair-use",
    terms_reviewed_at=date(2026, 12, 31),
    rate_limit_per_minute=10,
)


def _first(value: Any) -> str | None:
    if isinstance(value, list):
        value = value[0] if value else None
    return as_str(value) or None


def _salary(item: dict[str, Any]) -> str | None:
    low, high, currency = item.get("salaryMin"), item.get("salaryMax"), as_str(item.get("salaryCurrency"))
    if not isinstance(low, int | float) or not isinstance(high, int | float) or not currency:
        return None
    period = as_str(item.get("salaryPeriod")).lower()
    suffix = {"yearly": " per year", "monthly": " per month", "hourly": " per hour"}.get(period, "")
    return f"{currency} {int(low):,} - {int(high):,}{suffix}"


def parse_job(item: Any) -> NormalizedJob | None:
    if not isinstance(item, dict) or not item.get("id") or not item.get("jobTitle") or not item.get("url"):
        return None
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=str(item["id"]),
        title=str(item["jobTitle"]).strip(),
        company_name=as_str(item.get("companyName")) or "Unknown company",
        location_text=as_str(item.get("jobGeo")) or "Anywhere",
        description_html_or_text=as_str(item.get("jobDescription")) or as_str(item.get("jobExcerpt")),
        apply_url=as_str(item.get("url")),
        source_url=as_str(item.get("url")),
        posted_at=parse_iso_datetime(item.get("pubDate")),
        employment_type=_first(item.get("jobType")),
        raw_compensation_text=_salary(item),
        is_remote=True,
        work_mode_hint="remote",
        raw=item,
    )


class JobicyAdapter(FeedAdapter):
    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        params = {"count": "100", "industry": "engineering"}
        if cursor:
            params["cursor"] = cursor
        data = self._get(f"{API_URL}?{urlencode(params)}")
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceResponseInvalid("Jobicy returned an unexpected format.")
        jobs = [job for item in data["jobs"] if (job := parse_job(item))]
        return SourcePage(jobs, as_str(data.get("nextCursor")) or None)
