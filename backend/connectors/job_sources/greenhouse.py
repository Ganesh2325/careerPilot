"""Greenhouse public Job Board API (read-only GET endpoints, no authentication).

Docs: https://developers.greenhouse.io/job-board.html (source: github.com/grnhse/greenhouse-api-docs).
Reviewed 2026-12-30; see docs/integrations.md for the conditions we operate under.
"""

from __future__ import annotations

import html
from datetime import date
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
    as_str,
    parse_iso_datetime,
    require_board_token,
    source_error_from_http,
)

API_BASE = "https://boards-api.greenhouse.io/v1/boards"

METADATA = SourceMetadata(
    key="greenhouse",
    name="Greenhouse job boards",
    source_type=SourceType.ATS_PUBLIC_BOARD,
    permission_status=PermissionStatus.PERMITTED_WITH_CONDITIONS,
    access_method="Public Job Board API, GET only, no authentication, one board token per company",
    docs_url="https://developers.greenhouse.io/job-board.html",
    terms_url=None,
    terms_reviewed_at=date(2026, 12, 30),
    rate_limit_per_minute=30,
    requires_board_token=True,
)


def _format_cents(cents: Any) -> str | None:
    if isinstance(cents, int | float) and cents >= 0:
        return f"{int(cents) // 100:,}"
    return None


def compensation_text(ranges: Any) -> str | None:
    """``pay_input_ranges`` to text. Greenhouse does not state the pay period, so none is added."""
    if not isinstance(ranges, list):
        return None
    for item in ranges:
        if not isinstance(item, dict):
            continue
        low, high = _format_cents(item.get("min_cents")), _format_cents(item.get("max_cents"))
        currency = item.get("currency_type")
        if low and high and isinstance(currency, str) and currency:
            return f"{currency} {low} - {high}"
    return None


def parse_job(item: Any, *, board: str, company_name: str | None) -> NormalizedJob:
    if not isinstance(item, dict) or "id" not in item or not item.get("title"):
        raise SourceResponseInvalid("Greenhouse returned a job without an id or title.")
    location = item.get("location")
    content = item.get("content")
    url = as_str(item.get("absolute_url"))
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=f"{board}/{item['id']}",
        title=str(item["title"]).strip(),
        company_name=str(item.get("company_name") or company_name or board).strip(),
        location_text=str(location.get("name") or "").strip() if isinstance(location, dict) else "",
        # The API returns the description HTML entity-escaped; unescape once to get the HTML.
        description_html_or_text=html.unescape(content) if isinstance(content, str) else "",
        apply_url=url,
        source_url=url,
        # first_published is the posting date; updated_at is an edit time and is not used as one.
        posted_at=parse_iso_datetime(item.get("first_published")),
        raw_compensation_text=compensation_text(item.get("pay_input_ranges")),
        raw=item,
    )


class GreenhouseAdapter(JobSourceAdapter):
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
        board = require_board_token(query, source_name=METADATA.name)
        data = self._get(f"{API_BASE}/{quote(board)}/jobs?content=true")
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise SourceResponseInvalid("Greenhouse returned an unexpected list format.")
        return SourcePage([parse_job(item, board=board, company_name=query.company_name) for item in jobs])

    @staticmethod
    def _split(external_id: str) -> tuple[str, str]:
        board, _, job_id = external_id.partition("/")
        if not BOARD_TOKEN_RE.fullmatch(board) or not job_id.isdigit():
            raise SourceNotFound("Not a Greenhouse job reference.")
        return board, job_id

    def get_job_details(self, external_id: str) -> NormalizedJob:
        board, job_id = self._split(external_id)
        data = self._get(f"{API_BASE}/{quote(board)}/jobs/{job_id}?pay_transparency=true")
        return parse_job(data, board=board, company_name=None)

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        try:
            self.get_job_details(job.external_id)
        except SourceNotFound:
            return JobValidation(JobState.CLOSED, "Greenhouse no longer lists this job.")
        return JobValidation(JobState.OPEN)
