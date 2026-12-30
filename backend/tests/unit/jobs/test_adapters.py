from __future__ import annotations

from datetime import UTC, datetime

import pytest

from apps.jobs.normalize import html_to_text
from connectors.http import HttpClientError, HttpResponse, SafeHttpClient
from connectors.job_sources.ashby import AshbyAdapter
from connectors.job_sources.base import (
    JobState,
    NormalizedJob,
    SourceError,
    SourceNotFound,
    SourceQuery,
    SourceRateLimited,
    SourceResponseInvalid,
    SourceUnavailable,
)
from connectors.job_sources.greenhouse import GreenhouseAdapter
from connectors.job_sources.lever import LeverAdapter
from connectors.job_sources.manual import ManualAdapter
from connectors.job_sources.mock import DEMO_NOTICE, MockAdapter
from connectors.job_sources.user_url import UserUrlAdapter, extract_job_postings
from tests.helpers.http import FakeTransport, fake_resolver, fixture_json, fixture_text, html_response, json_response

GH_LIST = "https://boards-api.greenhouse.io/v1/boards/exampleco/jobs?content=true"
GH_JOB = "https://boards-api.greenhouse.io/v1/boards/exampleco/jobs/4011001?pay_transparency=true"
LEVER_LIST = "https://api.lever.co/v0/postings/examplelabs?mode=json"
ASHBY_LIST = "https://api.ashbyhq.com/posting-api/job-board/examplestudio?includeCompensation=true"
LEVER_ID = "11111111-2222-4333-8444-555555555555"


def _client(routes: dict[str, object], resolver_overrides: dict[str, list[str]] | None = None) -> SafeHttpClient:
    return SafeHttpClient(transport=FakeTransport(routes), resolver=fake_resolver(resolver_overrides))  # type: ignore[arg-type]


# Greenhouse ------------------------------------------------------------------------------


def test_greenhouse_board_parsing() -> None:
    adapter = GreenhouseAdapter(_client({GH_LIST: json_response(GH_LIST, fixture_json("greenhouse_jobs.json"))}))
    page = adapter.search_jobs(SourceQuery(board_token="exampleco", company_name="ExampleCo"))
    first, second = page.jobs
    assert first.source_key == "greenhouse"
    assert first.external_id == "exampleco/4011001"
    assert first.title == "Senior Backend Engineer (Remote)"
    assert first.company_name == "ExampleCo"
    assert first.location_text == "Remote - India"
    assert first.posted_at == datetime(2026, 12, 27, 9, 30, tzinfo=UTC)
    assert first.apply_url == "https://boards.greenhouse.io/exampleco/jobs/4011001"
    # Entity-escaped HTML is unescaped once; normalization then strips tags and the script.
    assert first.description_html_or_text.startswith("<p>Build <strong>Python</strong>")
    text = html_to_text(first.description_html_or_text)
    assert "alert" not in text
    assert "<" not in text
    assert "3-5 years of experience" in text
    # No first_published: the posting date stays unknown (updated_at is not a posting date).
    assert second.posted_at is None
    assert second.apply_url == "https://exampleco.example/careers?gh_jid=4011002"


def test_greenhouse_detail_with_pay_range() -> None:
    adapter = GreenhouseAdapter(_client({GH_JOB: json_response(GH_JOB, fixture_json("greenhouse_job.json"))}))
    job = adapter.get_job_details("exampleco/4011001")
    assert job.company_name == "ExampleCo"
    assert job.raw_compensation_text == "INR 2,500,000 - 3,500,000"
    assert adapter.validate_job(job).state == JobState.OPEN


def test_greenhouse_closed_job_and_failures() -> None:
    adapter = GreenhouseAdapter(_client({}))  # every URL answers 404
    job = NormalizedJob(source_key="greenhouse", external_id="exampleco/4011001", title="x", company_name="y")
    assert adapter.validate_job(job).state == JobState.CLOSED
    with pytest.raises(SourceNotFound):
        adapter.search_jobs(SourceQuery(board_token="exampleco"))
    with pytest.raises(SourceError) as exc:
        adapter.search_jobs(SourceQuery())
    assert exc.value.code == "board_token_required"
    with pytest.raises(SourceError):
        adapter.search_jobs(SourceQuery(board_token="../../etc"))

    busy = GreenhouseAdapter(_client({GH_LIST: HttpResponse(status=429, url=GH_LIST)}))
    with pytest.raises(SourceRateLimited):
        busy.search_jobs(SourceQuery(board_token="exampleco"))
    down = GreenhouseAdapter(_client({GH_LIST: HttpClientError("timeout", "slow", retryable=True)}))
    with pytest.raises(SourceUnavailable) as exc:
        down.search_jobs(SourceQuery(board_token="exampleco"))
    assert exc.value.retryable is True
    weird = GreenhouseAdapter(_client({GH_LIST: json_response(GH_LIST, {"unexpected": []})}))
    with pytest.raises(SourceResponseInvalid):
        weird.search_jobs(SourceQuery(board_token="exampleco"))


# Lever -----------------------------------------------------------------------------------


def test_lever_postings_parsing() -> None:
    adapter = LeverAdapter(_client({LEVER_LIST: json_response(LEVER_LIST, fixture_json("lever_postings.json"))}))
    java, support = adapter.search_jobs(SourceQuery(board_token="examplelabs", company_name="Example Labs")).jobs
    assert java.external_id == f"examplelabs/{LEVER_ID}"
    assert java.title == "Java Developer"
    assert java.company_name == "Example Labs"
    assert java.location_text == "Bengaluru"
    assert java.employment_type == "Full-time"
    assert java.work_mode_hint == "hybrid"
    assert java.source_url == f"https://jobs.lever.co/examplelabs/{LEVER_ID}"
    assert java.apply_url.endswith("/apply")
    assert java.posted_at == datetime(2026, 12, 26, 12, tzinfo=UTC)
    assert java.raw_compensation_text == "INR 1,200,000 - 1,800,000 per year"
    text = html_to_text(java.description_html_or_text)
    assert "Requirements" in text
    assert "- 2+ years of experience" in text
    assert "health insurance" in text
    assert support.is_remote is True
    assert support.posted_at is None
    assert support.raw_compensation_text is None


def test_lever_detail_and_validation() -> None:
    detail_url = f"https://api.lever.co/v0/postings/examplelabs/{LEVER_ID}?mode=json"
    posting = fixture_json("lever_postings.json")[0]
    adapter = LeverAdapter(_client({detail_url: json_response(detail_url, posting)}))
    job = adapter.get_job_details(f"examplelabs/{LEVER_ID}")
    assert job.title == "Java Developer"
    assert adapter.validate_job(job).state == JobState.OPEN
    gone = NormalizedJob(source_key="lever", external_id="examplelabs/other", title="x", company_name="y")
    assert adapter.validate_job(gone).state == JobState.CLOSED


# Ashby -----------------------------------------------------------------------------------


def test_ashby_board_parsing_skips_unlisted_jobs() -> None:
    adapter = AshbyAdapter(_client({ASHBY_LIST: json_response(ASHBY_LIST, fixture_json("ashby_board.json"))}))
    assert adapter.get_source_metadata().permission_status == "pending_review"
    (job,) = adapter.search_jobs(SourceQuery(board_token="examplestudio")).jobs
    assert job.title == "Data Engineer"
    assert job.work_mode_hint == "hybrid"
    assert job.posted_at == datetime(2026, 12, 20, 8, tzinfo=UTC)
    assert job.raw_compensation_text == "$90K – $120K per year"
    assert job.employment_type == "FullTime"


# Mock and manual -------------------------------------------------------------------------


def test_mock_source_is_deterministic_and_labeled() -> None:
    now = datetime(2026, 12, 30, tzinfo=UTC)
    adapter = MockAdapter(now=lambda: now)
    meta = adapter.get_source_metadata()
    assert meta.is_mock is True
    assert "Demo data" in meta.name
    first = adapter.search_jobs(SourceQuery()).jobs
    second = adapter.search_jobs(SourceQuery()).jobs
    assert [j.external_id for j in first] == [j.external_id for j in second]
    assert all(DEMO_NOTICE in j.description_html_or_text for j in first)
    assert all(j.apply_url.startswith("https://example.com/demo-jobs/") for j in first)
    assert any(j.posted_at is None for j in first)
    assert adapter.get_job_details("demo-001").posted_at == datetime(2026, 12, 29, tzinfo=UTC)
    with pytest.raises(SourceNotFound):
        adapter.get_job_details("demo-999")


def test_manual_adapter_builds_unverifiable_jobs() -> None:
    adapter = ManualAdapter()
    job = adapter.build_job(title=" QA Engineer ", company_name="Acme", description_text="Test things.")
    assert job.source_key == "manual"
    assert job.title == "QA Engineer"
    assert len(job.external_id) == 32
    assert adapter.validate_job(job).state == JobState.UNKNOWN
    with pytest.raises(SourceError):
        adapter.search_jobs(SourceQuery())


# User-provided URL -----------------------------------------------------------------------

PAGE = "https://careers.examplewidgets.example/jobs/backend"


def test_jsonld_job_posting_is_parsed() -> None:
    adapter = UserUrlAdapter(_client({PAGE: html_response(PAGE, fixture_text("jsonld_job_page.html"))}))
    job = adapter.get_job_details(PAGE)
    assert job.source_key == "user_url"
    assert job.title == "Backend Engineer"
    assert job.company_name == "Example Widgets Pvt Ltd"
    assert job.location_text == "Chennai, TN, IN"
    assert job.posted_at == datetime(2026, 12, 26, tzinfo=UTC)
    assert job.employment_type == "FULL_TIME"
    assert job.raw_compensation_text == "INR 1,000,000 - 1,400,000 per year"
    assert job.external_id == f"{PAGE}#EW-77"
    assert "steal" not in html_to_text(job.description_html_or_text)


def test_page_without_job_posting_is_no_job_found() -> None:
    adapter = UserUrlAdapter(_client({PAGE: html_response(PAGE, fixture_text("no_jobposting_page.html"))}))
    with pytest.raises(SourceNotFound) as exc:
        adapter.get_job_details(PAGE)
    assert exc.value.code == "no_job_found"
    assert extract_job_postings(fixture_text("no_jobposting_page.html")) == []


def test_user_url_redirect_to_private_network_is_refused() -> None:
    routes = {PAGE: HttpResponse(status=302, url=PAGE, headers={"location": "http://metadata.example/"})}
    adapter = UserUrlAdapter(_client(routes, {"metadata.example": ["169.254.169.254"]}))
    with pytest.raises(SourceError) as exc:
        adapter.get_job_details(PAGE)
    assert exc.value.code == "unsafe_url"


def test_ats_links_are_delegated_to_the_provider_adapter() -> None:
    client = _client({GH_JOB: json_response(GH_JOB, fixture_json("greenhouse_job.json"))})
    adapter = UserUrlAdapter(client, {"greenhouse": GreenhouseAdapter(client)})
    job = adapter.get_job_details("https://job-boards.greenhouse.io/exampleco/jobs/4011001?gh_src=abc")
    assert (job.source_key, job.external_id) == ("greenhouse", "exampleco/4011001")


def test_user_url_validation() -> None:
    expired = fixture_text("jsonld_job_page.html").replace("2027-02-28T00:00:00Z", "2020-01-01T00:00:00Z")
    job = NormalizedJob(source_key="user_url", external_id=PAGE, title="x", company_name="y", source_url=PAGE)
    assert UserUrlAdapter(_client({PAGE: html_response(PAGE, expired)})).validate_job(job).state == JobState.CLOSED
    assert UserUrlAdapter(_client({})).validate_job(job).state == JobState.CLOSED  # 404
    page = fixture_text("jsonld_job_page.html")
    assert UserUrlAdapter(_client({PAGE: html_response(PAGE, page)})).validate_job(job).state == JobState.OPEN
