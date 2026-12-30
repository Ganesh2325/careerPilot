"""Lever Postings API (read-only GET endpoints for published postings, no authentication).

Docs: https://github.com/lever/postings-api. Reviewed 2026-12-30; see docs/integrations.md.
Only the global instance (api.lever.co) is used. EU-hosted boards (api.eu.lever.co) are not
supported yet.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote

from connectors.http import HttpClientError, SafeHttpClient

from .base import (
    BOARD_TOKEN_RE,
    JobSourceAdapter,
    JobState,
    JobValidation,
    NormalizedJob,
    PermissionStatus,
    SourceMetadata,
    SourceNotFound,
    SourcePage,
    SourceQuery,
    SourceResponseInvalid,
    SourceType,
    as_dict,
    as_str,
    require_board_token,
    source_error_from_http,
)

API_BASE = "https://api.lever.co/v0/postings"

METADATA = SourceMetadata(
    key="lever",
    name="Lever job sites",
    source_type=SourceType.ATS_PUBLIC_BOARD,
    permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
    access_method="Public Postings API, GET only, no authentication, one site name per company",
    docs_url="https://github.com/lever/postings-api",
    terms_url=None,
    terms_reviewed_at=date(2026, 12, 30),
    rate_limit_per_minute=30,
    requires_board_token=True,
)

_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}


def _interval(value: Any) -> str:
    text = str(value or "").lower()
    for word, label in (("year", "per year"), ("month", "per month"), ("hour", "per hour")):
        if word in text:
            return f" {label}"
    return ""


def compensation_text(salary: Any, description: Any) -> str | None:
    if isinstance(salary, dict):
        low, high, currency = salary.get("min"), salary.get("max"), salary.get("currency")
        if isinstance(low, int | float) and isinstance(high, int | float) and isinstance(currency, str):
            return f"{currency} {int(low):,} - {int(high):,}{_interval(salary.get('interval'))}"
    if isinstance(description, str) and description.strip():
        return description.strip()
    return None


def _created_at(value: Any) -> datetime | None:
    # createdAt (milliseconds since the epoch) is returned by the API but is not in the documented
    # field table. It is the time the posting was created in Lever, which is the closest stated date.
    if isinstance(value, int) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    return None


def _description(item: dict[str, Any]) -> str:
    parts = [item.get("description") or item.get("descriptionPlain") or ""]
    for block in item.get("lists") or []:
        if isinstance(block, dict) and block.get("content"):
            parts.append(f"<h3>{block.get('text') or ''}</h3><ul>{block['content']}</ul>")
    parts.append(item.get("additional") or item.get("additionalPlain") or "")
    return "\n".join(str(p) for p in parts if p)


def parse_posting(item: Any, *, site: str, company_name: str | None) -> NormalizedJob:
    if not isinstance(item, dict) or not item.get("id") or not item.get("text"):
        raise SourceResponseInvalid("Lever returned a posting without an id or title.")
    categories = as_dict(item.get("categories"))
    hosted = as_str(item.get("hostedUrl"))
    apply = as_str(item.get("applyUrl")) or hosted
    workplace = _WORKPLACE.get(str(item.get("workplaceType") or "").lower())
    commitment = categories.get("commitment")
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=f"{site}/{item['id']}",
        title=str(item["text"]).strip(),
        company_name=(company_name or site).strip(),
        location_text=str(categories.get("location") or "").strip(),
        description_html_or_text=_description(item),
        apply_url=apply,
        source_url=hosted or apply,
        posted_at=_created_at(item.get("createdAt")),
        employment_type=str(commitment) if commitment else None,
        raw_compensation_text=compensation_text(item.get("salaryRange"), item.get("salaryDescriptionPlain")),
        is_remote=True if workplace == "remote" else None,
        work_mode_hint=workplace,
        raw=item,
    )


class LeverAdapter(JobSourceAdapter):
    def __init__(self, client: SafeHttpClient) -> None:
        self._client = client

    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def _get(self, url: str) -> Any:
        try:
            return self._client.get_json(url)
        except HttpClientError as exc:
            raise source_error_from_http(exc, source_name=METADATA.name) from exc

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        site = require_board_token(query, source_name=METADATA.name)
        data = self._get(f"{API_BASE}/{quote(site)}?mode=json")
        if not isinstance(data, list):
            raise SourceResponseInvalid("Lever returned an unexpected list format.")
        return SourcePage([parse_posting(item, site=site, company_name=query.company_name) for item in data])

    def get_job_details(self, external_id: str) -> NormalizedJob:
        site, _, posting_id = external_id.partition("/")
        if not BOARD_TOKEN_RE.fullmatch(site) or not posting_id:
            raise SourceNotFound("Not a Lever posting reference.")
        data = self._get(f"{API_BASE}/{quote(site)}/{quote(posting_id)}?mode=json")
        return parse_posting(data, site=site, company_name=None)

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        try:
            self.get_job_details(job.external_id)
        except SourceNotFound:
            return JobValidation(JobState.CLOSED, "Lever no longer lists this posting.")
        return JobValidation(JobState.OPEN)
