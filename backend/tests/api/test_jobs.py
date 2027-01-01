"""Jobs API: discovery, provenance, dedup, user decisions, search runs, and isolation. No network."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.jobs import sources
from apps.jobs.models import JobListing
from connectors.http import HttpClientError, HttpResponse
from connectors.job_sources import mock
from connectors.job_sources.base import (
    JobSourceAdapter,
    JobValidation,
    NormalizedJob,
    PermissionStatus,
    SourceMetadata,
    SourcePage,
    SourceQuery,
    SourceType,
    SourceUnavailable,
)
from connectors.job_sources.mcp import SERVERS
from tests.api.conftest import PASSWORD, client_for
from tests.helpers.http import FakeTransport, fake_resolver, fixture_json, fixture_text, html_response, json_response

JOBS = "/api/v1/jobs/"
GH_LIST = "https://boards-api.greenhouse.io/v1/boards/exampleco/jobs?content=true"
GH_JOB = "https://boards-api.greenhouse.io/v1/boards/exampleco/jobs/4011001?pay_transparency=true"
PAGE = "https://careers.examplewidgets.example/jobs/backend"


@pytest.fixture(autouse=True)
def transport(monkeypatch: pytest.MonkeyPatch) -> FakeTransport:
    """Every outbound request in this module goes to this fake; DNS is faked too."""
    cache.clear()
    fake = FakeTransport()
    monkeypatch.setattr(sources, "get_transport", lambda: fake)
    monkeypatch.setattr(sources, "get_resolver", lambda: fake_resolver({"internal.example.com": ["10.0.0.7"]}))
    return fake


class _FakeSource(JobSourceAdapter):
    def __init__(self, key: str, error: Exception) -> None:
        self.error = error
        self.meta = SourceMetadata(
            key=key,
            name=f"Test source {key}",
            source_type=SourceType.OFFICIAL_API,
            permission_status=PermissionStatus.PERMITTED,
            access_method="test",
            docs_url=None,
            terms_url=None,
            terms_reviewed_at=None,
            rate_limit_per_minute=60,
        )

    def get_source_metadata(self) -> SourceMetadata:
        return self.meta

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        raise self.error

    def get_job_details(self, external_id: str) -> NormalizedJob:
        raise self.error

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        raise self.error


@pytest.fixture
def failing_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    flaky = _FakeSource("flaky", SourceUnavailable("Test source is down (HTTP 503)."))
    broken = _FakeSource("broken", RuntimeError("bug"))
    monkeypatch.setattr(sources, "extra_adapters", lambda: [flaky, broken])


def search(client: APIClient, **body: Any) -> dict[str, Any]:
    response = client.post(f"{JOBS}search/", body, format="json")
    assert response.status_code == 202, response.content
    run = client.get(f"{JOBS}search-runs/{response.json()['id']}/").json()
    return run


def listing_by_title(client: APIClient, title: str, **params: Any) -> dict[str, Any]:
    results = client.get(JOBS, {"page_size": 100, **params}).json()["results"]
    return next(r for r in results if r["title"] == title)


def titles(client: APIClient, **params: Any) -> list[str]:
    return [r["title"] for r in client.get(JOBS, {"page_size": 100, **params}).json()["results"]]


# Search runs -------------------------------------------------------------------------------


def test_mock_search_stores_labeled_demo_jobs(client: APIClient) -> None:
    run = search(client, sources=["mock"])
    assert run["status"] == "completed"
    assert run["sources"] == [
        {
            "key": "mock",
            "status": "completed",
            "fetched": 10,
            "new": 10,
            "duplicates": 0,
            "error_code": None,
            "error_message": None,
        }
    ]
    assert run["totals"] == {"fetched": 10, "new": 10, "updated": 0, "duplicates": 0}
    assert run["started_at"]
    assert run["completed_at"]

    page = client.get(JOBS).json()
    assert page["count"] == 10
    job = listing_by_title(client, "Java Backend Engineer")
    assert set(job) == {
        "id", "title", "company_name", "location_text", "work_mode", "employment_type", "experience", "salary",
        "skills", "source", "sources_count", "apply_url", "source_url", "posted_at", "first_discovered_at",
        "last_verified_at", "freshness", "status", "user_state", "excluded_company", "has_probable_duplicates",
        "match", "created_at",
    }  # fmt: skip
    assert job["match"] is None  # no workflow has evaluated it yet
    assert job["source"] == {"key": "mock", "name": mock.METADATA.name, "is_mock": True}
    assert job["work_mode"] == "hybrid"
    assert job["experience"] == {"min_years": 2, "max_years": None, "text": "2+ years of backend experience"}
    assert job["salary"] == {
        "min": 1200000,
        "max": 1800000,
        "currency": "INR",
        "period": "year",
        "text": "₹12 - 18 LPA",
    }
    assert {"Java", "Spring Boot", "Kafka", "PostgreSQL", "AWS"} <= set(job["skills"])
    assert job["freshness"] == {"status": "new", "age_days": 1, "is_stale": False}
    assert job["status"] == "active"
    assert job["user_state"] == "discovered"
    assert job["sources_count"] == 1

    undated = listing_by_title(client, "Machine Learning Engineer")
    assert undated["posted_at"] is None
    assert undated["freshness"]["status"] == "unknown_posting_date"
    assert listing_by_title(client, "DevOps Engineer")["salary"] is None

    detail = client.get(f"{JOBS}{job['id']}/").json()
    assert detail["description_text"].startswith(mock.DEMO_NOTICE)
    assert "<" not in detail["description_text"]
    assert detail["source_references"][0]["source_key"] == "mock"
    assert detail["source_references"][0]["external_id"] == "demo-001"


def test_repeated_search_updates_instead_of_duplicating(client: APIClient) -> None:
    search(client, sources=["mock"])
    again = search(client, sources=["mock"])
    assert again["totals"] == {"fetched": 10, "new": 0, "updated": 10, "duplicates": 0}
    assert client.get(JOBS).json()["count"] == 10


def test_search_builds_query_from_profile_and_filters_locally(client: APIClient) -> None:
    profile = client.post(
        "/api/v1/profile/search-profiles/",
        {
            "name": "Java",
            "target_titles": ["Java Backend Engineer"],
            "alternative_titles": ["Data Analyst"],
            "locations": ["Bangalore", "Remote"],
            "posting_freshness_days": 7,
        },
        format="json",
    ).json()
    run = search(client, search_profile_id=profile["id"], sources=["mock"])
    assert run["query"]["keywords"] == ["Java Backend Engineer", "Data Analyst"]
    assert run["query"]["freshness_days"] == 7
    assert run["sources"][0]["fetched"] == 10
    # Data Analyst is in Mumbai and 20 days old; the two Java roles are in Bengaluru and remote.
    assert sorted(titles(client)) == ["Java Backend Engineer", "Senior Java Backend Engineer"]


def test_search_without_body_uses_default_profile_and_skips_boards_without_subscriptions(client: APIClient) -> None:
    client.post(
        "/api/v1/profile/search-profiles/", {"name": "Py", "target_titles": ["Python Developer"]}, format="json"
    )
    run = search(client)
    by_key = {s["key"]: s for s in run["sources"]}
    assert by_key["mock"]["status"] == "completed"
    assert by_key["greenhouse"]["status"] == "skipped"
    assert by_key["greenhouse"]["error_code"] == "no_board_subscriptions"
    assert "ashby" not in by_key  # pending review: never enabled
    assert run["status"] == "completed"
    assert titles(client) == ["Python Developer", "Python Developer"]


def test_scenario_i_one_failing_source_does_not_stop_the_others(client: APIClient, failing_sources: None) -> None:
    run = search(client, sources=["mock", "flaky", "broken"])
    assert run["status"] == "completed_with_errors"
    by_key = {s["key"]: s for s in run["sources"]}
    assert by_key["flaky"] == {
        "key": "flaky",
        "status": "failed",
        "fetched": 0,
        "new": 0,
        "duplicates": 0,
        "error_code": "source_unavailable",
        "error_message": "Test source is down (HTTP 503).",
    }
    assert by_key["broken"]["status"] == "failed"
    assert by_key["broken"]["error_code"] == "internal_error"
    assert by_key["mock"]["new"] == 10
    assert client.get(JOBS).json()["count"] == 10  # jobs from the working source were saved

    only_failing = search(client, sources=["flaky"])
    assert only_failing["status"] == "failed"


def test_search_validation(client: APIClient, other_client: APIClient) -> None:
    bad = client.post(f"{JOBS}search/", {"sources": ["linkedin"]}, format="json")
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "unknown_source"
    manual = client.post(f"{JOBS}search/", {"sources": ["manual"]}, format="json")
    assert manual.json()["error"]["code"] == "source_not_searchable"
    profile = other_client.post(
        "/api/v1/profile/search-profiles/", {"name": "Theirs", "target_titles": ["X"]}, format="json"
    ).json()
    assert client.post(f"{JOBS}search/", {"search_profile_id": profile["id"]}, format="json").status_code == 404
    assert client.post(f"{JOBS}search/", {"freshness_days": 0}, format="json").status_code == 400


def test_unverified_email_cannot_start_a_search(make_user: Callable[..., User]) -> None:
    client = client_for(make_user(verified=False))
    response = client.post(f"{JOBS}search/", {"sources": ["mock"]}, format="json")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "email_not_verified"
    assert JobListing.objects.count() == 0


def test_search_runs_list(client: APIClient) -> None:
    first = search(client, sources=["mock"])
    page = client.get(f"{JOBS}search-runs/").json()
    assert page["count"] == 1
    assert page["results"][0]["id"] == first["id"]
    assert set(page["results"][0]) == {
        "id", "status", "query", "sources", "totals", "started_at", "completed_at", "created_at"
    }  # fmt: skip


def test_excluded_company_is_flagged(client: APIClient) -> None:
    client.post(
        "/api/v1/profile/companies/", {"kind": "excluded", "name": "Contoso Demo Systems Pvt Ltd"}, format="json"
    )
    search(client, sources=["mock"])
    flagged = {r["title"]: r["excluded_company"] for r in client.get(JOBS, {"page_size": 100}).json()["results"]}
    assert flagged["Senior Java Backend Engineer"] is True
    assert flagged["DevOps Engineer"] is True
    assert flagged["Java Backend Engineer"] is False


# Board sources -----------------------------------------------------------------------------


def test_board_subscriptions_and_greenhouse_search(client: APIClient, transport: FakeTransport) -> None:
    url = f"{JOBS}board-subscriptions/"
    created = client.post(
        url, {"source_key": "greenhouse", "board_token": "exampleco", "company_name": "ExampleCo"}, format="json"
    )
    assert created.status_code == 201
    assert set(created.json()) == {"id", "source_key", "board_token", "company_name", "created_at"}
    assert client.post(url, {"source_key": "greenhouse", "board_token": "exampleco"}, format="json").status_code == 409
    bad_token = client.post(url, {"source_key": "greenhouse", "board_token": "../admin"}, format="json")
    assert bad_token.status_code == 400
    for key in ("ashby", "mock", "nope"):
        response = client.post(url, {"source_key": key, "board_token": "exampleco"}, format="json")
        assert response.status_code == 400, key
        assert response.json()["error"]["code"] == "invalid_source"
    assert client.get(url).json()["count"] == 1

    transport.routes[GH_LIST] = json_response(GH_LIST, fixture_json("greenhouse_jobs.json"))
    run = search(client, sources=["greenhouse"])
    assert run["sources"][0] | {"key": "greenhouse"} == {
        "key": "greenhouse",
        "status": "completed",
        "fetched": 2,
        "new": 2,
        "duplicates": 0,
        "error_code": None,
        "error_message": None,
    }
    assert transport.requests[0].headers["User-Agent"].startswith("CareerPilotBot/")
    backend = listing_by_title(client, "Senior Backend Engineer (Remote)")
    assert backend["company_name"] == "ExampleCo"
    assert backend["work_mode"] == "remote"
    assert backend["source"] == {"key": "greenhouse", "name": "Greenhouse job boards", "is_mock": False}
    designer = listing_by_title(client, "Product Designer")
    assert designer["posted_at"] is None
    assert designer["freshness"]["status"] == "unknown_posting_date"

    # The same Greenhouse job pasted as a link is recognized by its ATS id without fetching.
    before = len(transport.requests)
    imported = client.post(
        f"{JOBS}import-url/",
        {"url": "https://job-boards.greenhouse.io/exampleco/jobs/4011001?utm_source=newsletter"},
        format="json",
    )
    assert imported.status_code == 200
    assert imported.json()["duplicate"] is True
    assert imported.json()["id"] == backend["id"]
    assert len(transport.requests) == before

    sub_id = created.json()["id"]
    assert client.delete(f"{url}{sub_id}/").status_code == 204
    assert client.get(url).json()["count"] == 0


def test_greenhouse_board_failure_is_recorded(client: APIClient, transport: FakeTransport) -> None:
    client.post(f"{JOBS}board-subscriptions/", {"source_key": "greenhouse", "board_token": "exampleco"}, format="json")
    transport.routes[GH_LIST] = HttpClientError("timeout", "The source did not respond in time.", retryable=True)
    run = search(client, sources=["greenhouse", "mock"])
    assert run["status"] == "completed_with_errors"
    gh = run["sources"][0]
    assert (gh["status"], gh["error_code"]) == ("failed", "source_unavailable")
    assert gh["error_message"].startswith("exampleco: ")
    assert run["sources"][1]["new"] == 10


def test_sources_endpoint(client: APIClient) -> None:
    body = {s["key"]: s for s in client.get(f"{JOBS}sources/").json()}
    mcp = {s.key for s in SERVERS}
    assert set(body) == {"greenhouse", "lever", "ashby", "mock", "manual", "user_url"} | mcp
    assert all(not body[k]["available"] and body[k]["permission_status"] == "pending_review" for k in mcp)
    assert "add dice to MCP_SOURCES" in body["dice"]["setup_hint"]
    assert set(body["greenhouse"]) == {
        "key", "name", "source_type", "permission_status", "access_method", "docs_url", "terms_url",
        "terms_reviewed_at", "rate_limit_per_minute", "requires_board_token", "available", "is_mock", "setup_hint",
    }  # fmt: skip
    assert body["greenhouse"]["available"] is True
    assert body["greenhouse"]["permission_status"] == "permitted_with_conditions"
    assert body["greenhouse"]["requires_board_token"] is True
    assert body["greenhouse"]["terms_reviewed_at"] == "2026-12-30"
    assert body["ashby"]["available"] is False
    assert body["ashby"]["permission_status"] == "pending_review"
    assert body["mock"]["is_mock"] is True


# Listing filters ---------------------------------------------------------------------------


def test_list_filters_ordering_and_pagination(client: APIClient) -> None:
    search(client, sources=["mock"])
    assert set(titles(client, q="java")) == {
        "Software Development Engineer Intern",  # matched through its skills
        "Senior Java Backend Engineer",
        "Java Backend Engineer",
    }
    assert set(titles(client, q="kubernetes")) == {"Senior Java Backend Engineer", "DevOps Engineer"}
    assert set(titles(client, company="contoso")) == {"Senior Java Backend Engineer", "DevOps Engineer"}
    assert set(titles(client, location="pune")) == {"Backend Engineer (Python)", "Python Developer"}
    assert set(titles(client, work_mode="remote,onsite")) == {
        "Senior Java Backend Engineer",
        "Machine Learning Engineer",
        "Software Development Engineer Intern",
    }
    assert set(titles(client, freshness_days=5)) == {  # demo jobs posted 0 to 4 days ago
        "Java Backend Engineer",
        "Senior Java Backend Engineer",
        "Python Developer",
        "Software Development Engineer Intern",
    }
    assert "Machine Learning Engineer" not in titles(client, freshness_days=365)  # unknown date excluded
    assert len(titles(client, source="mock")) == 10
    assert titles(client, source="greenhouse") == []
    assert len(titles(client, status="active")) == 10
    assert titles(client, status="closed") == []

    by_title = titles(client, ordering="title")
    assert by_title == sorted(by_title)
    by_posted = titles(client, ordering="-posted_at")
    assert by_posted[0] == "Software Development Engineer Intern"  # posted today
    assert by_posted[-1] == "Machine Learning Engineer"  # unknown posting date sorts last

    page = client.get(JOBS, {"page_size": 3, "ordering": "title"}).json()
    assert page["count"] == 10
    assert len(page["results"]) == 3
    assert page["next"]
    assert page["previous"] is None
    assert client.get(JOBS, {"page_size": 500}).json()["results"].__len__() == 10  # capped at 100

    for params in ({"work_mode": "space"}, {"ordering": "salary"}, {"freshness_days": "x"}, {"status": "gone"}):
        response = client.get(JOBS, params)
        assert response.status_code == 400, params
        assert "error" in response.json()


def test_save_reject_restore(client: APIClient) -> None:
    search(client, sources=["mock"])
    job = listing_by_title(client, "Data Analyst")
    base = f"{JOBS}{job['id']}"

    saved = client.post(f"{base}/save/").json()
    assert saved["user_state"] == "saved"
    assert titles(client, user_state="saved") == ["Data Analyst"]
    assert client.post(f"{base}/unsave/").json()["user_state"] == "discovered"

    rejected = client.post(f"{base}/reject/", {"reason": "Too far from home"}, format="json").json()
    assert rejected["user_state"] == "rejected"
    assert rejected["rejection_reason"] == "Too far from home"
    assert "Data Analyst" not in titles(client)  # hidden by default
    assert "Data Analyst" in titles(client, include_rejected="true")
    assert titles(client, user_state="rejected") == ["Data Analyst"]
    assert client.get(f"{base}/").status_code == 200  # still readable directly

    # A later search sees the job again but does not resurface it.
    search(client, sources=["mock"])
    assert "Data Analyst" not in titles(client)

    restored = client.post(f"{base}/restore/").json()
    assert restored["user_state"] == "discovered"
    assert restored["rejection_reason"] == ""
    assert "Data Analyst" in titles(client)
    actions = [a["action"] for a in client.get("/api/v1/account/audit-log/").json()["results"]]
    assert {"jobs.saved", "jobs.unsaved", "jobs.rejected", "jobs.restored"} <= set(actions)


def test_verify(client: APIClient, transport: FakeTransport) -> None:
    search(client, sources=["mock"])
    job = listing_by_title(client, "Data Analyst")
    verified = client.post(f"{JOBS}{job['id']}/verify/").json()
    assert verified["status"] == "active"
    assert verified["last_verified_at"] >= job["last_verified_at"]

    client.post(f"{JOBS}board-subscriptions/", {"source_key": "greenhouse", "board_token": "exampleco"}, format="json")
    transport.routes[GH_LIST] = json_response(GH_LIST, fixture_json("greenhouse_jobs.json"))
    search(client, sources=["greenhouse"])
    gh = listing_by_title(client, "Senior Backend Engineer (Remote)")

    transport.routes[GH_JOB] = HttpClientError("connection_failed", "Could not connect.", retryable=True)
    unchanged = client.post(f"{JOBS}{gh['id']}/verify/").json()
    assert unchanged["status"] == "active"
    assert unchanged["last_verified_at"] == gh["last_verified_at"]
    row = JobListing.objects.get(pk=gh["id"])
    assert row.last_access_error == "source_unavailable"
    assert row.last_accessed_at is not None

    transport.routes[GH_JOB] = HttpResponse(status=404, url=GH_JOB)
    closed = client.post(f"{JOBS}{gh['id']}/verify/").json()
    assert closed["status"] == "closed"
    assert titles(client, status="closed") == ["Senior Backend Engineer (Remote)"]


# Manual entry and links --------------------------------------------------------------------


def test_manual_entry(client: APIClient) -> None:
    body = {
        "title": "QA Engineer",
        "company_name": "Example Widgets Pvt Ltd",
        "location_text": "Kochi",
        "work_mode": "onsite",
        "description_text": "Test our apps with Selenium and Python. 1-2 years of experience. Pay ₹6 - 8 LPA.",
        "apply_url": "https://example.com/apply/qa",
        "posted_at": "2026-12-20T00:00:00Z",
    }
    response = client.post(f"{JOBS}manual/", body, format="json")
    assert response.status_code == 201
    job = response.json()
    assert job["source"] == {"key": "manual", "name": "Added by you", "is_mock": False}
    assert job["status"] == "unknown"
    assert job["last_verified_at"] is None
    assert job["work_mode"] == "onsite"
    assert job["experience"]["min_years"] == 1
    assert job["experience"]["max_years"] == 2
    assert job["salary"]["min"] == 600000
    assert job["salary"]["period"] == "year"
    assert job["posted_at"] == "2026-12-20T00:00:00Z"
    assert job["description_text"] == body["description_text"]

    minimal = client.post(
        f"{JOBS}manual/", {"title": "Ops", "company_name": "Acme", "description_text": "Run things."}, format="json"
    ).json()
    assert minimal["work_mode"] == "unknown"
    assert minimal["salary"] is None
    assert minimal["apply_url"] == ""

    for bad in ({"apply_url": "javascript:alert(1)"}, {"title": ""}, {"posted_at": "2999-01-01T00:00:00Z"}):
        assert client.post(f"{JOBS}manual/", {**body, **bad}, format="json").status_code == 400, bad


def test_import_url(client: APIClient, transport: FakeTransport) -> None:
    transport.routes[PAGE] = html_response(PAGE, fixture_text("jsonld_job_page.html"))
    created = client.post(f"{JOBS}import-url/", {"url": PAGE}, format="json")
    assert created.status_code == 201
    job = created.json()
    assert job["duplicate"] is False
    assert job["title"] == "Backend Engineer"
    assert job["company_name"] == "Example Widgets Pvt Ltd"
    assert job["source"]["key"] == "user_url"
    assert job["salary"] == {
        "min": 1000000,
        "max": 1400000,
        "currency": "INR",
        "period": "year",
        "text": "INR 1,000,000 - 1,400,000 per year",
    }
    assert "steal" not in job["description_text"]
    assert job["experience"]["min_years"] == 2

    fetches = len(transport.requests)
    again = client.post(f"{JOBS}import-url/", {"url": f"{PAGE}/?utm_source=mail#top"}, format="json")
    assert again.status_code == 200
    assert again.json()["duplicate"] is True
    assert again.json()["id"] == job["id"]
    assert len(transport.requests) == fetches
    assert client.get(JOBS).json()["count"] == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/admin",
        "https://internal.example.com/jobs/1",
        "http://169.254.169.254/latest/meta-data/",
        "ftp://example.com/job",
        "https://user:pw@example.com/job",
    ],
)
def test_import_url_rejects_unsafe_urls(client: APIClient, transport: FakeTransport, url: str) -> None:
    response = client.post(f"{JOBS}import-url/", {"url": url}, format="json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unsafe_url"
    assert transport.requests == []


def test_import_url_errors(client: APIClient, transport: FakeTransport) -> None:
    transport.routes[PAGE] = HttpResponse(status=302, url=PAGE, headers={"location": "https://internal.example.com/"})
    redirected = client.post(f"{JOBS}import-url/", {"url": PAGE}, format="json")
    assert (redirected.status_code, redirected.json()["error"]["code"]) == (400, "unsafe_url")

    transport.routes[PAGE] = html_response(PAGE, fixture_text("no_jobposting_page.html"))
    none = client.post(f"{JOBS}import-url/", {"url": PAGE}, format="json")
    assert (none.status_code, none.json()["error"]["code"]) == (422, "no_job_found")

    transport.routes[PAGE] = HttpResponse(status=503, url=PAGE)
    down = client.post(f"{JOBS}import-url/", {"url": PAGE}, format="json")
    assert (down.status_code, down.json()["error"]["code"]) == (502, "source_unavailable")
    assert JobListing.objects.count() == 0


# Duplicates --------------------------------------------------------------------------------


def _python_pair(client: APIClient) -> tuple[dict[str, Any], dict[str, Any]]:
    search(client, sources=["mock"])
    results = client.get(JOBS, {"q": "Python Developer", "page_size": 100}).json()["results"]
    pair = [r for r in results if r["title"] == "Python Developer"]
    assert len(pair) == 2
    return pair[0], pair[1]


def test_probable_duplicate_is_recorded_not_merged(client: APIClient) -> None:
    first, second = _python_pair(client)
    assert first["has_probable_duplicates"] is True
    assert second["has_probable_duplicates"] is True
    detail = client.get(f"{JOBS}{first['id']}/").json()
    (dup,) = detail["probable_duplicates"]
    assert dup["id"] == second["id"]
    assert dup["score"] >= 0.8
    assert dup["reasons"] == ["same_company", "same_title", "same_location", "similar_description"]
    assert listing_by_title(client, "Data Analyst")["has_probable_duplicates"] is False

    resolved = client.post(
        f"{JOBS}{first['id']}/duplicates/resolve/",
        {"other_id": second["id"], "decision": "not_duplicate"},
        format="json",
    ).json()
    assert resolved["has_probable_duplicates"] is False
    assert resolved["probable_duplicates"] == []
    assert client.get(JOBS).json()["count"] == 10


def test_resolving_as_duplicate_merges_provenance(client: APIClient) -> None:
    first, second = _python_pair(client)
    client.post(f"{JOBS}{second['id']}/save/")
    merged = client.post(
        f"{JOBS}{first['id']}/duplicates/resolve/", {"other_id": second["id"], "decision": "duplicate"}, format="json"
    )
    assert merged.status_code == 200
    body = merged.json()
    assert body["sources_count"] == 2
    assert sorted(r["external_id"] for r in body["source_references"]) == ["demo-005", "demo-006"]
    assert body["user_state"] == "saved"
    assert body["has_probable_duplicates"] is False
    assert client.get(f"{JOBS}{second['id']}/").status_code == 404
    assert client.get(JOBS).json()["count"] == 9

    # The next search re-sees demo-006 through its moved source reference: no new listing.
    run = search(client, sources=["mock"])
    assert run["totals"]["new"] == 0
    assert client.get(JOBS).json()["count"] == 9


def test_resolve_requires_a_flagged_pair(client: APIClient) -> None:
    search(client, sources=["mock"])
    a = listing_by_title(client, "Data Analyst")
    b = listing_by_title(client, "DevOps Engineer")
    response = client.post(
        f"{JOBS}{a['id']}/duplicates/resolve/", {"other_id": b["id"], "decision": "duplicate"}, format="json"
    )
    assert (response.status_code, response.json()["error"]["code"]) == (400, "not_a_probable_duplicate")
    bad = client.post(f"{JOBS}{a['id']}/duplicates/resolve/", {"other_id": b["id"], "decision": "maybe"}, format="json")
    assert bad.status_code == 400


def test_exact_duplicate_across_sources_is_merged(client: APIClient, transport: FakeTransport) -> None:
    search(client, sources=["mock"])
    job = listing_by_title(client, "Data Analyst")
    # Imported by link with tracking parameters: same canonical URL as the stored listing, so no fetch.
    url = "https://www.example.com/demo-jobs/demo-007/?utm_campaign=x"
    response = client.post(f"{JOBS}import-url/", {"url": url}, format="json")
    assert response.status_code == 200
    assert response.json()["id"] == job["id"]
    assert transport.requests == []


# Isolation, dashboard, privacy -------------------------------------------------------------


def test_other_users_jobs_are_invisible(client: APIClient, make_user: Callable[..., User]) -> None:
    owner = client_for(make_user())
    search(owner, sources=["mock"])
    job = owner.get(JOBS).json()["results"][0]
    run = owner.get(f"{JOBS}search-runs/").json()["results"][0]
    sub = owner.post(
        f"{JOBS}board-subscriptions/", {"source_key": "lever", "board_token": "examplelabs"}, format="json"
    ).json()
    first, second = (r for r in owner.get(JOBS, {"q": "Python Developer"}).json()["results"])

    assert client.get(JOBS).json()["count"] == 0
    assert client.get(f"{JOBS}search-runs/").json()["count"] == 0
    assert client.get(f"{JOBS}board-subscriptions/").json()["count"] == 0
    requests = [
        ("get", f"{JOBS}{job['id']}/", None),
        ("post", f"{JOBS}{job['id']}/save/", None),
        ("post", f"{JOBS}{job['id']}/unsave/", None),
        ("post", f"{JOBS}{job['id']}/reject/", {"reason": "x"}),
        ("post", f"{JOBS}{job['id']}/restore/", None),
        ("post", f"{JOBS}{job['id']}/verify/", None),
        ("post", f"{JOBS}{first['id']}/duplicates/resolve/", {"other_id": second["id"], "decision": "duplicate"}),
        ("get", f"{JOBS}search-runs/{run['id']}/", None),
        ("delete", f"{JOBS}board-subscriptions/{sub['id']}/", None),
    ]
    for method, url, body in requests:
        response = getattr(client, method)(url, body, format="json")
        assert response.status_code == 404, (method, url)
        assert response.json()["error"]["code"] == "not_found"

    # The owner's data is untouched.
    assert owner.get(f"{JOBS}{job['id']}/").json()["user_state"] == "discovered"
    assert owner.get(f"{JOBS}board-subscriptions/").json()["count"] == 1
    assert owner.get(f"{JOBS}{first['id']}/").json()["has_probable_duplicates"] is True


def test_my_duplicate_cannot_be_resolved_against_another_users_job(client: APIClient, other_client: APIClient) -> None:
    mine = client.post(f"{JOBS}manual/", {"title": "A", "company_name": "B", "description_text": "c"}, format="json")
    theirs = other_client.post(
        f"{JOBS}manual/", {"title": "A", "company_name": "B", "description_text": "c"}, format="json"
    )
    response = client.post(
        f"{JOBS}{mine.json()['id']}/duplicates/resolve/",
        {"other_id": theirs.json()["id"], "decision": "duplicate"},
        format="json",
    )
    assert response.status_code == 404


def test_jobs_endpoints_require_authentication(anon: APIClient) -> None:
    for url in (JOBS, f"{JOBS}sources/", f"{JOBS}search-runs/", f"{JOBS}board-subscriptions/"):
        assert anon.get(url).status_code == 401
    assert anon.post(f"{JOBS}search/", {}, format="json").status_code == 401


def test_dashboard_tracks_jobs_discovered(client: APIClient) -> None:
    client.post("/api/v1/profile/search-profiles/", {"name": "Any", "target_titles": ["Engineer"]}, format="json")
    before = client.get("/api/v1/dashboard/summary/").json()
    assert before["pipeline"]["jobs_discovered"] == {"value": 0, "tracked": True}
    assert {"code": "run_job_search", "title": "Run your first job search", "href": "/jobs"} in before["next_actions"]

    run = search(client, sources=["mock"])  # uses the default profile: titles containing "Engineer"
    assert run["totals"]["new"] == 9  # "Engineer" also matches "Developer" titles
    job = listing_by_title(client, "DevOps Engineer")
    client.post(f"{JOBS}{job['id']}/reject/", {}, format="json")
    after = client.get("/api/v1/dashboard/summary/").json()
    assert after["pipeline"]["jobs_discovered"] == {"value": 8, "tracked": True}
    assert "run_job_search" not in [a["code"] for a in after["next_actions"]]
    assert "Job search started" in [a["label"] for a in after["recent_activity"]]


def test_export_includes_jobs_and_account_deletion_removes_them(client: APIClient, user: User) -> None:
    from apps.accounts.privacy import collect_user_data

    search(client, sources=["mock"])
    client.post(f"{JOBS}board-subscriptions/", {"source_key": "greenhouse", "board_token": "exampleco"}, format="json")
    data = json.loads(json.dumps(collect_user_data(user), default=str))
    assert len(data["job_listings"]) == 10
    assert len(data["job_source_references"]) == 10
    assert len(data["job_search_runs"]) == 1
    assert len(data["job_board_subscriptions"]) == 1
    assert len(data["job_deduplication_records"]) == 1

    assert client.post("/api/v1/account/delete/", {"password": PASSWORD}, format="json").status_code == 204
    assert JobListing.objects.count() == 0
    from apps.jobs.models import JobDeduplicationRecord, JobSearchRun, JobSourceReference

    assert JobSourceReference.objects.count() == JobDeduplicationRecord.objects.count() == 0
    assert JobSearchRun.objects.count() == 0
