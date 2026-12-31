"""Free job feeds, tested against payloads shaped like the providers' documented responses."""

from __future__ import annotations

from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from ai.matching.scoring import location_matches
from connectors.http import SafeHttpClient
from connectors.job_sources.adzuna import AdzunaAdapter
from connectors.job_sources.base import SourceQuery, SourceResponseInvalid
from connectors.job_sources.jobicy import JobicyAdapter
from connectors.job_sources.registry import build_registry
from connectors.job_sources.remotive import RemotiveAdapter
from tests.helpers.http import FakeTransport, fake_resolver


class FakeClient:
    def __init__(self, payload: Any) -> None:
        self.payload, self.urls = payload, []

    def get_json(self, url: str) -> Any:
        self.urls.append(url)
        return self.payload


def test_remotive_parses_documented_fields() -> None:
    job = {
        "id": 123,
        "url": "https://remotive.com/remote-jobs/software-dev/backend-123",
        "title": "Backend Developer",
        "company_name": "Example",
        "job_type": "full_time",
        "publication_date": "2026-12-29T10:23:26",
        "candidate_required_location": "Worldwide",
        "salary": "$40,000 - $50,000",
        "description": "<p>Java</p>",
    }
    [parsed] = RemotiveAdapter(FakeClient({"jobs": [job, {"id": 1}]})).search_jobs(SourceQuery()).jobs  # type: ignore[arg-type]
    assert (parsed.title, parsed.company_name, parsed.work_mode_hint) == ("Backend Developer", "Example", "remote")
    assert parsed.source_url == job["url"]
    assert parsed.posted_at is not None


def test_jobicy_parses_fields_and_follows_cursor() -> None:
    job = {
        "id": 9,
        "url": "https://jobicy.com/jobs/9",
        "jobTitle": "Full Stack Engineer",
        "companyName": "Example",
        "jobType": ["Full-Time"],
        "jobGeo": "Anywhere",
        "jobDescription": "<p>React</p>",
        "pubDate": "2026-12-30T12:00:00+00:00",
        "salaryMin": 1000,
        "salaryMax": 2000,
        "salaryCurrency": "USD",
        "salaryPeriod": "monthly",
    }
    client = FakeClient({"jobs": [job], "nextCursor": "abc"})
    page = JobicyAdapter(client).search_jobs(SourceQuery(), "prev")  # type: ignore[arg-type]
    assert page.next_cursor == "abc"
    assert "cursor=prev" in client.urls[0]
    assert page.jobs[0].raw_compensation_text == "USD 1,000 - 2,000 per month"
    assert page.jobs[0].employment_type == "Full-Time"


def test_adzuna_searches_each_role_and_drops_estimated_salary() -> None:
    result = {
        "id": "77",
        "title": "Java Developer",
        "company": {"display_name": "Example"},
        "location": {"display_name": "Bangalore, Karnataka"},
        "description": "Spring Boot",
        "redirect_url": "https://www.adzuna.in/land/ad/77",
        "created": "2026-12-30T08:00:00Z",
        "salary_min": 500000,
        "salary_max": 900000,
        "salary_is_predicted": "1",
    }
    client = FakeClient({"results": [result]})
    adapter = AdzunaAdapter(client, app_id="id", app_key="secret", country="in")  # type: ignore[arg-type]
    query = SourceQuery(keywords=("Java Developer", "Backend Developer"), freshness_days=7)
    page = adapter.search_jobs(query)
    params = parse_qs(urlsplit(client.urls[0]).query)
    assert (params["what"], params["max_days_old"]) == (["Java Developer"], ["7"])
    assert page.next_cursor == "1"
    assert page.jobs[0].location_text == "Bangalore, Karnataka, India"
    assert page.jobs[0].raw_compensation_text is None
    assert "secret" not in page.jobs[0].source_url + page.jobs[0].external_id
    assert adapter.search_jobs(query, "1").next_cursor is None


@pytest.mark.parametrize("adapter", [RemotiveAdapter, JobicyAdapter])
def test_unexpected_payload_is_reported(adapter: type) -> None:
    with pytest.raises(SourceResponseInvalid):
        adapter(FakeClient([])).search_jobs(SourceQuery())


def test_adzuna_is_listed_but_disabled_without_a_key() -> None:
    client = SafeHttpClient(transport=FakeTransport(), resolver=fake_resolver())
    registry = build_registry(client, enable_mock=False)
    available = {e.metadata.key: e.available for e in registry.catalog()}
    assert (available["remotive"], available["jobicy"], available["adzuna"]) == (True, True, False)
    keyed = build_registry(client, enable_mock=False, adzuna_app_id="a", adzuna_app_key="b")
    assert keyed.is_enabled("adzuna")


@pytest.mark.parametrize(
    ("job_location", "mode", "wanted", "expected"),
    [
        ("Bengaluru", "onsite", "India", True),
        ("Worldwide", "remote", "India", True),
        ("APAC", "remote", "Pune", True),
        ("Anywhere", "remote", "remote India", True),
        ("USA Only", "remote", "India", False),
        ("Europe", "remote", "India", False),
        ("Berlin", "onsite", "India", False),
    ],
)
def test_india_searches_include_indian_cities_and_open_remote_roles(
    job_location: str, mode: str, wanted: str, expected: bool
) -> None:
    assert location_matches(job_location, mode, wanted) is expected
