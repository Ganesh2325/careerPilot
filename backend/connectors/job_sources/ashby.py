"""Ashby public job posting API.

Status: pending_review. The official page (developers.ashbyhq.com/docs/public-job-posting-api)
could not be read from the build environment on 2026-12-30; only its search-result summary
was visible, which confirms the endpoint and the ``includeCompensation`` flag. The field names
below come from third-party write-ups and must be checked against the official page before
this adapter's permission status is changed. Until then the registry refuses to enable it.
"""

from __future__ import annotations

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
    as_dict,
    as_str,
    parse_iso_datetime,
    require_board_token,
    source_error_from_http,
)

API_BASE = "https://api.ashbyhq.com/posting-api/job-board"

METADATA = SourceMetadata(
    key="ashby",
    name="Ashby job boards",
    source_type=SourceType.ATS_PUBLIC_BOARD,
    permission_status=PermissionStatus.PENDING_REVIEW,
    access_method="Public job posting API, GET only, no authentication, one job board name per company",
    docs_url="https://developers.ashbyhq.com/docs/public-job-posting-api",
    terms_url=None,
    terms_reviewed_at=date(2026, 12, 30),
    rate_limit_per_minute=30,
    requires_board_token=True,
)

_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}


def parse_posting(item: Any, *, board: str, company_name: str | None) -> NormalizedJob:
    if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
        raise SourceResponseInvalid("Ashby returned a posting without an id or title.")
    workplace = _WORKPLACE.get(str(item.get("workplaceType") or "").lower())
    summary = as_str(as_dict(item.get("compensation")).get("compensationTierSummary"))
    job_url = as_str(item.get("jobUrl"))
    apply_url = as_str(item.get("applyUrl")) or job_url
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=f"{board}/{item['id']}",
        title=str(item["title"]).strip(),
        company_name=(company_name or board).strip(),
        location_text=str(item.get("location") or "").strip(),
        description_html_or_text=str(item.get("descriptionHtml") or item.get("descriptionPlain") or ""),
        apply_url=apply_url,
        source_url=job_url or apply_url,
        posted_at=parse_iso_datetime(item.get("publishedAt")),
        employment_type=str(item["employmentType"]) if item.get("employmentType") else None,
        raw_compensation_text=summary or None,
        is_remote=item.get("isRemote") if isinstance(item.get("isRemote"), bool) else None,
        work_mode_hint=workplace,
        raw=item,
    )


class AshbyAdapter(JobSourceAdapter):
    def __init__(self, client: SafeHttpClient) -> None:
        self._client = client

    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def _board(self, board: str, company_name: str | None) -> list[NormalizedJob]:
        try:
            data = self._client.get_json(f"{API_BASE}/{quote(board)}?includeCompensation=true")
        except HttpClientError as exc:
            raise source_error_from_http(exc, source_name=METADATA.name) from exc
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise SourceResponseInvalid("Ashby returned an unexpected list format.")
        listed = [j for j in jobs if not (isinstance(j, dict) and j.get("isListed") is False)]
        return [parse_posting(item, board=board, company_name=company_name) for item in listed]

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        board = require_board_token(query, source_name=METADATA.name)
        return SourcePage(self._board(board, query.company_name))

    def get_job_details(self, external_id: str) -> NormalizedJob:
        # No single-posting endpoint is used; the board list is the documented surface.
        board, _, posting_id = external_id.partition("/")
        if not BOARD_TOKEN_RE.fullmatch(board) or not posting_id:
            raise SourceNotFound("Not an Ashby posting reference.")
        for job in self._board(board, None):
            if job.external_id == external_id:
                return job
        raise SourceNotFound("Ashby no longer lists this posting.")

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        try:
            self.get_job_details(job.external_id)
        except SourceNotFound:
            return JobValidation(JobState.CLOSED, "Ashby no longer lists this posting.")
        return JobValidation(JobState.OPEN)
