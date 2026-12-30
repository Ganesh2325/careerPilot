"""Import one job from a link the user pasted.

1. A link to a supported ATS job page is delegated to that provider's enabled adapter.
2. Otherwise the page is fetched once through the SSRF-safe client and the schema.org
   ``JobPosting`` in ``<script type="application/ld+json">`` is read. Page HTML is not scraped.
3. No JobPosting found: SourceNotFound with code ``no_job_found``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from html.parser import HTMLParser
from typing import Any

from connectors.http import HttpClientError, SafeHttpClient

from .ats_urls import extract_ats_id
from .base import (
    JobSourceAdapter,
    JobState,
    JobValidation,
    NormalizedJob,
    PermissionStatus,
    SourceError,
    SourceMetadata,
    SourceNotFound,
    SourcePage,
    SourceQuery,
    SourceType,
    as_str,
    parse_iso_datetime,
    source_error_from_http,
)

METADATA = SourceMetadata(
    key="user_url",
    name="Link you added",
    source_type=SourceType.USER_URL,
    permission_status=PermissionStatus.PERMITTED,
    access_method="One fetch of a page the user chose, reading its schema.org JobPosting data",
    docs_url="https://schema.org/JobPosting",
    terms_url=None,
    terms_reviewed_at=date(2026, 12, 30),
    rate_limit_per_minute=30,
    supports_search=False,
)

MAX_JSONLD_BLOCKS = 20


class _JsonLdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._buffer: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "script":
            return
        kind = (dict(attrs).get("type") or "").split(";")[0].strip().lower()
        if kind == "application/ld+json" and len(self.blocks) < MAX_JSONLD_BLOCKS:
            self._buffer = []

    def handle_data(self, data: str) -> None:
        if self._buffer is not None:
            self._buffer.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._buffer is not None:
            self.blocks.append("".join(self._buffer))
            self._buffer = None


def _walk(node: Any, depth: int = 0) -> Iterator[dict[str, Any]]:
    if depth > 6:
        return
    if isinstance(node, list):
        for item in node:
            yield from _walk(item, depth + 1)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            yield node
        if "@graph" in node:
            yield from _walk(node["@graph"], depth + 1)


def extract_job_postings(page_html: str) -> list[dict[str, Any]]:
    """Every schema.org JobPosting object found in the page's JSON-LD blocks."""
    collector = _JsonLdCollector()
    collector.feed(page_html)
    collector.close()
    postings: list[dict[str, Any]] = []
    for block in collector.blocks:
        try:
            data = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        postings.extend(_walk(data))
    return postings


def _text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return _text(value.get("name"))
    return ""


def _location(posting: dict[str, Any]) -> str:
    places = posting.get("jobLocation")
    places = places if isinstance(places, list) else [places]
    names: list[str] = []
    for place in places:
        if not isinstance(place, dict):
            continue
        address = place.get("address")
        if isinstance(address, dict):
            parts = [_text(address.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry")]
            label = ", ".join(p for p in parts if p)
        else:
            label = _text(address) or _text(place)
        if label and label not in names:
            names.append(label)
    return "; ".join(names)


_UNITS = {"YEAR": "per year", "MONTH": "per month", "HOUR": "per hour", "WEEK": "per week", "DAY": "per day"}


def _salary(posting: dict[str, Any]) -> str | None:
    salary = posting.get("baseSalary")
    if not isinstance(salary, dict):
        return None
    currency = _text(salary.get("currency"))
    value = salary.get("value")
    if not currency or not isinstance(value, dict):
        return None
    unit = _UNITS.get(str(value.get("unitText") or "").upper(), "")
    low, high, single = value.get("minValue"), value.get("maxValue"), value.get("value")
    if isinstance(low, int | float) and isinstance(high, int | float):
        amount = f"{int(low):,} - {int(high):,}"
    elif isinstance(single, int | float):
        amount = f"{int(single):,}"
    else:
        return None
    return f"{currency} {amount} {unit}".strip()


def _employment_type(value: Any) -> str | None:
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str)), None)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _external_id(posting: dict[str, Any], page_url: str) -> str:
    identifier = posting.get("identifier")
    if isinstance(identifier, dict):
        value = identifier.get("value")
        if isinstance(value, str | int) and str(value).strip():
            return f"{page_url}#{str(value).strip()}"[:300]
    return page_url.split("#", 1)[0][:300]


def posting_to_job(posting: dict[str, Any], *, page_url: str) -> NormalizedJob:
    title = _text(posting.get("title"))
    company = _text(posting.get("hiringOrganization"))
    if not title:
        raise SourceNotFound("The page's job data has no title.", code="no_job_found")
    remote = str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE"
    url = as_str(posting.get("url"))
    apply_url = url if url.startswith(("https://", "http://")) else page_url
    return NormalizedJob(
        source_key=METADATA.key,
        external_id=_external_id(posting, page_url),
        title=title,
        company_name=company or "Unknown company",
        location_text=_location(posting),
        description_html_or_text=_text(posting.get("description")),
        apply_url=apply_url,
        source_url=page_url,
        posted_at=parse_iso_datetime(posting.get("datePosted")),
        employment_type=_employment_type(posting.get("employmentType")),
        raw_compensation_text=_salary(posting),
        is_remote=True if remote else None,
        work_mode_hint="remote" if remote else None,
        raw=posting,
    )


def _expired(posting: dict[str, Any], now: datetime) -> bool:
    valid_through = parse_iso_datetime(posting.get("validThrough"))
    return valid_through is not None and valid_through < now


class UserUrlAdapter(JobSourceAdapter):
    def __init__(self, client: SafeHttpClient, ats_adapters: Mapping[str, JobSourceAdapter] | None = None) -> None:
        # User links may be plain http; every hop is still validated by the client.
        self._client = client.with_options(require_https=False)
        self._ats = dict(ats_adapters or {})

    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        raise SourceError("Links are imported one at a time.", code="not_supported")

    def _fetch_page(self, url: str) -> tuple[str, str]:
        try:
            response = self._client.get(url, accept="text/html,application/xhtml+xml")
        except HttpClientError as exc:
            raise source_error_from_http(exc, source_name="The page") from exc
        if response.status in (404, 410):
            raise SourceNotFound("The page no longer exists.", code="no_job_found")
        if response.status != 200:
            raise source_error_from_http(
                HttpClientError("http_error", f"HTTP {response.status}", status=response.status),
                source_name="The page",
            )
        return response.url, response.text()

    def get_job_details(self, external_id: str) -> NormalizedJob:
        """``external_id`` is the page URL."""
        ats = extract_ats_id(external_id)
        if ats is not None and ats.board and ats.provider in self._ats:
            return self._ats[ats.provider].get_job_details(f"{ats.board}/{ats.job_id}")
        page_url, page_html = self._fetch_page(external_id)
        postings = extract_job_postings(page_html)
        if not postings:
            raise SourceNotFound("No job posting data was found on that page.", code="no_job_found")
        return posting_to_job(postings[0], page_url=page_url)

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        url = job.source_url or job.apply_url
        try:
            _, page_html = self._fetch_page(url)
        except SourceNotFound:
            return JobValidation(JobState.CLOSED, "The page no longer exists.")
        postings = extract_job_postings(page_html)
        if postings and _expired(postings[0], datetime.now(tz=UTC)):
            return JobValidation(JobState.CLOSED, "The posting's validThrough date has passed.")
        return JobValidation(JobState.OPEN if postings else JobState.UNKNOWN)
