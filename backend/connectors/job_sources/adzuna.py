"""Adzuna job search API: on-site, hybrid, and remote jobs for India and other countries.

Needs a free app id and key from https://developer.adzuna.com/ (ADZUNA_APP_ID, ADZUNA_APP_KEY).
Show "Jobs by Adzuna" next to results. Adzuna returns a shortened description.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from connectors.http import SafeHttpClient

from .base import (
    NormalizedJob,
    PermissionStatus,
    SourceMetadata,
    SourcePage,
    SourceQuery,
    SourceResponseInvalid,
    SourceType,
    as_dict,
    as_str,
    parse_iso_datetime,
)
from .feed import FeedAdapter

API_BASE = "https://api.adzuna.com/v1/api/jobs"
SETUP_HINT = (
    "Create a free key at https://developer.adzuna.com/, add ADZUNA_APP_ID and ADZUNA_APP_KEY to .env, "
    "then restart CareerPilot."
)
COUNTRIES = {"in": ("India", "INR"), "gb": ("United Kingdom", "GBP"), "us": ("United States", "USD")}

METADATA = SourceMetadata(
    key="adzuna",
    name="Adzuna (India and more)",
    source_type=SourceType.OFFICIAL_API,
    permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
    access_method="Official search API with your own free key. Jobs by Adzuna.",
    docs_url="https://developer.adzuna.com/",
    terms_url="https://developer.adzuna.com/docs/terms_of_service",
    terms_reviewed_at=None,
    rate_limit_per_minute=20,
    setup_hint=SETUP_HINT,
)


def parse_job(item: Any, *, country: str) -> NormalizedJob | None:
    if not isinstance(item, dict) or not item.get("id") or not item.get("title") or not item.get("redirect_url"):
        return None
    country_name, currency = COUNTRIES.get(country, (country.upper(), ""))
    location = as_str(as_dict(item.get("location")).get("display_name"))
    if country_name.lower() not in location.lower():
        location = f"{location}, {country_name}" if location else country_name
    low, high = item.get("salary_min"), item.get("salary_max")
    pay = None
    # Adzuna estimates some salaries; only amounts the advert stated are kept.
    stated = str(item.get("salary_is_predicted", "0")) != "1"
    if stated and currency and isinstance(low, int | float) and isinstance(high, int | float):
        pay = f"{currency} {int(low):,} - {int(high):,} per year"
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=f"{country}/{item['id']}",
        title=str(item["title"]).strip(),
        company_name=as_str(as_dict(item.get("company")).get("display_name")) or "Unknown company",
        location_text=location,
        description_html_or_text=as_str(item.get("description")),
        apply_url=as_str(item.get("redirect_url")),
        source_url=as_str(item.get("redirect_url")),
        posted_at=parse_iso_datetime(item.get("created")),
        employment_type=as_str(item.get("contract_time")) or None,
        raw_compensation_text=pay,
        raw=item,
    )


class AdzunaAdapter(FeedAdapter):
    def __init__(self, client: SafeHttpClient, *, app_id: str, app_key: str, country: str = "in") -> None:
        super().__init__(client)
        self._app_id, self._app_key = app_id, app_key
        self._country = country if country.isalpha() and len(country) == 2 else "in"

    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        # One request per role; the cursor is the index of the next role.
        roles = list(query.keywords[:5]) or ["software developer"]
        index = int(cursor) if cursor and cursor.isdigit() else 0
        params = {
            "app_id": self._app_id,
            "app_key": self._app_key,
            "results_per_page": "50",
            "what": roles[index],
            "sort_by": "date",
            "content-type": "application/json",
        }
        if query.freshness_days:
            params["max_days_old"] = str(query.freshness_days)
        data = self._get(f"{API_BASE}/{self._country}/search/1?{urlencode(params)}")
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceResponseInvalid("Adzuna returned an unexpected format.")
        jobs = [job for item in data["results"] if (job := parse_job(item, country=self._country))]
        return SourcePage(jobs, str(index + 1) if index + 1 < len(roles) else None)
