"""Freshness, unstated locations and salary periods, and one verdict across every enforcement point."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from ai.matching.preferences import evaluate, hard_filter_reason, verdict
from ai.matching.scoring import CandidateInput, JobInput, score_job
from apps.agents.agents.common import job_from, location_ok
from apps.jobs.freshness import within_days
from apps.jobs.services import matches_query
from connectors.job_sources.base import NormalizedJob, SourceQuery

TODAY = date(2026, 3, 15)


def job(**kw: Any) -> JobInput:
    return JobInput(**{"id": "j", "title": "Backend Engineer", "description_text": "Java", **kw})


def status(j: JobInput, c: CandidateInput, key: str) -> str:
    return next(x.status for x in evaluate(j, c, today=TODAY) if x.preference == key)


@pytest.mark.parametrize(
    ("posted", "expected"),
    [
        ("2026-03-15T23:59:00+00:00", "match"),
        ("2026-03-08T00:00:00+00:00", "match"),  # exactly 7 calendar days
        ("2026-03-07T23:59:59+00:00", "mismatch"),
        ("2026-03-08T02:00:00+05:30", "mismatch"),  # 7 March in UTC
        (None, "not_stated"),
    ],
)
def test_freshness_is_a_calendar_age_against_the_injected_date(posted: str | None, expected: str) -> None:
    wants = CandidateInput(freshness_days=7)
    assert status(job(posted_at=posted), wants, "posting_freshness_days") == expected
    assert bool(hard_filter_reason(job(posted_at=posted), wants, today=TODAY)) is (expected == "mismatch")


def test_freshness_needs_a_clock() -> None:
    with pytest.raises(ValueError, match="today"):
        evaluate(job(posted_at="2026-03-01T00:00:00+00:00"), CandidateInput(freshness_days=7))


def test_within_days_uses_the_same_boundary() -> None:
    now = datetime(2026, 3, 15, 23, 0, tzinfo=UTC)
    assert within_days(datetime(2026, 3, 8, 0, 0, tzinfo=UTC), 7, now)
    assert not within_days(datetime(2026, 3, 7, 23, 0, tzinfo=UTC), 7, now)


@pytest.mark.parametrize("wants", [CandidateInput(preferred_locations=("Pune",)), CandidateInput(countries=("India",))])
def test_unstated_location_is_kept_and_reported(wants: CandidateInput) -> None:
    found = verdict(job(), wants, today=TODAY)
    assert found.reason is None
    assert found.warnings == ("Location not stated by the posting.",)
    report = score_job(job(), wants, today=TODAY)
    assert report["location"] == {"fit": None, "detail": "Location not stated by the posting."}
    assert "Location not stated by the posting." in report["reasons_against"]
    assert verdict(job(location_text="Berlin, Germany"), wants, today=TODAY).reason


def test_unstated_location_does_not_rank_like_a_mismatch() -> None:
    wants = CandidateInput(preferred_locations=("Pune",))
    unstated = score_job(job(), wants)["score"]
    assert unstated > score_job(job(location_text="Berlin"), wants)["score"]


def test_known_remote_without_text() -> None:
    remote = job(work_mode="remote")
    assert verdict(remote, CandidateInput(preferred_locations=("Remote",))).reason is None
    assert verdict(remote, CandidateInput(preferred_locations=("Pune",))).reason


@pytest.mark.parametrize(
    ("location", "query", "kept"),
    [
        ("", SourceQuery(locations=("Pune",)), True),
        ("Berlin", SourceQuery(locations=("Pune",)), False),
        ("", SourceQuery(locations=("India", "Remote"), countries=("India",)), True),
        ("Springfield", SourceQuery(locations=("India", "Remote"), countries=("India",)), True),
        ("Berlin, Germany", SourceQuery(locations=("India", "Remote"), countries=("India",)), False),
    ],
)
def test_search_filtering_keeps_unstated_places(location: str, query: SourceQuery, kept: bool) -> None:
    item = NormalizedJob(source_key="mock", external_id="1", title="Dev", company_name="A", location_text=location)
    assert matches_query(item, query, datetime(2026, 3, 15, tzinfo=UTC)) is kept


def test_quality_review_location_helper_keeps_unstated_places() -> None:
    assert location_ok({"location_text": "", "work_mode": "unknown"}, ["Pune"])
    assert not location_ok({"location_text": "Berlin", "work_mode": "unknown"}, ["Pune"])


@pytest.mark.parametrize("key", ["min_salary", "preferred_salary"])
@pytest.mark.parametrize(
    ("high", "currency", "period", "expected"),
    [
        (1_200_000, "INR", "year", "match"),
        (1_199_999, "INR", "year", "mismatch"),
        (100_000, "INR", "month", "match"),
        (99_999, "INR", "month", "mismatch"),
        (10, "INR", "hour", "not_stated"),
        (10, "INR", None, "not_stated"),
        (10, None, "year", "not_stated"),
        (10, "USD", "year", "not_stated"),
    ],
)
def test_annual_salary_comparison(key: str, high: int, currency: str | None, period: str | None, expected: str) -> None:
    wants = CandidateInput(**{key: 1_200_000, "salary_currency": "INR"})  # type: ignore[arg-type]
    paid = job(salary_max=high, salary_currency=currency, salary_period=period)
    assert status(paid, wants, key) == expected
    blocked = verdict(paid, wants).reason is not None
    assert blocked is (key == "min_salary" and expected == "mismatch")


def test_excluded_company_is_part_of_the_shared_rule() -> None:
    wants = CandidateInput(excluded_companies=("badco",))
    assert verdict(job(company_keys=("badco",)), wants).reason
    assert verdict(job(company_keys=("goodco",)), wants).reason is None


def test_soft_and_eligibility_preferences_never_block() -> None:
    wants = CandidateInput(
        preferred_salary=10, salary_currency="INR", target_companies=("X",), requires_sponsorship=True
    )
    posted = (TODAY - timedelta(days=400)).isoformat()
    paid = job(salary_max=1, salary_currency="INR", salary_period="year", posted_at=posted)
    assert verdict(paid, wants, today=TODAY).reason is None


def test_discovery_and_verification_times_are_not_posting_dates() -> None:
    listing = {
        "id": "j",
        "title": "Backend Engineer",
        "first_discovered_at": "2000-01-01T00:00:00+00:00",
        "last_verified_at": "2000-01-01T00:00:00+00:00",
        "posted_at": None,
    }
    assert status(job_from(listing), CandidateInput(freshness_days=7), "posting_freshness_days") == "not_stated"
