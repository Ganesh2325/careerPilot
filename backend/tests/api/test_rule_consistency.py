"""The same job gets the same verdict from the prefilter, the quality check and approval."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from ai.matching.preferences import LOCATION_NOT_STATED
from ai.schemas.contracts import SearchIntent
from apps.accounts.models import User
from apps.agents.agents.discovery import PrefilterAgent
from apps.agents.tools import listing_dict
from apps.applications import checks
from apps.applications.models import JobApplication
from apps.jobs.models import JobListing
from apps.jobs.services import start_search
from apps.preferences.models import CareerSearchProfile
from tests.api.test_applications import act, create, create_job, facts, get, prepared, transport  # noqa: F401


class Context:
    def __init__(self, jobs: list[dict[str, Any]], criteria: dict[str, Any]) -> None:
        self.intent, self.input, self.settings = SearchIntent(), {}, {}
        self.tools = type("T", (), {"call": lambda _self, name, **_: jobs})()
        self.outputs_ = {"deduplicate": {"candidates": []}, "load_preferences": {"criteria": criteria}}

    def output_of(self, key: str) -> dict[str, Any]:
        return self.outputs_.get(key, {})


@pytest.mark.parametrize(
    ("location", "age_days", "passes"),
    [
        ("Pune, India", 7, True),
        ("Pune, India", 8, False),
        ("Berlin, Germany", 1, False),
        ("", None, True),
    ],
)
def test_prefilter_quality_check_and_approve_agree(
    client: APIClient,
    user: User,
    facts: dict[str, str],  # noqa: F811
    location: str,
    age_days: int | None,
    passes: bool,
) -> None:
    # Prepare while nothing restricts the job, then set the preferences every check reads.
    posted = None if age_days is None else (timezone.now() - timedelta(days=age_days)).isoformat()
    app = prepared(client, location_text=location, posted_at=posted)
    CareerSearchProfile.objects.create(
        owner=user, name="Backend", target_titles=["Java Backend Developer"], locations=["Pune"],
        posting_freshness_days=7, is_default=True,
    )  # fmt: skip
    application = JobApplication.objects.get(pk=app["id"])
    criteria = checks.criteria_from_preferences(user)

    listing = listing_dict(JobListing.objects.get(pk=app["job_id"]))
    prefilter = PrefilterAgent().run(Context([listing], criteria)).output  # type: ignore[arg-type]
    quality = checks.run(application)
    check = next(c for c in quality["checks"] if c["key"] == "preferences")
    act(client, app["id"], "approve", {"checksum": app["review_checksum"]}, expect=200 if passes else 409)

    assert (prefilter["kept"] == [app["job_id"]]) is passes
    assert check["passed"] is passes
    if not passes:
        assert check["findings"] == [prefilter["filtered_out"][0]["reason"]]
        assert get(client, app["id"])["status"] != "approved"
    elif not location:
        assert LOCATION_NOT_STATED in quality["warnings"]
        assert any("Location not stated" in note for note in prefilter["limitations"])


def test_unstated_location_stays_approvable_from_the_start(
    client: APIClient,
    user: User,
    facts: dict[str, str],  # noqa: F811
) -> None:
    CareerSearchProfile.objects.create(
        owner=user, name="Backend", target_titles=["Java Backend Developer"], countries=["India"], is_default=True
    )
    app = act(client, create(client, create_job(client, location_text="")["id"])["id"], "prepare")
    assert app["readiness"] == "ready_for_review", app["blockers"]
    act(client, app["id"], "approve", {"checksum": app["review_checksum"]})


def test_job_list_freshness_filter_uses_calendar_days(client: APIClient) -> None:
    midnight = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    for index, (title, posted) in enumerate(
        [("Edge", midnight - timedelta(days=7)), ("Old", midnight - timedelta(days=7, seconds=1))]
    ):
        create_job(client, title=title, posted_at=posted.isoformat(), apply_url=f"https://example.com/jobs/{index}")
    found = client.get("/api/v1/jobs/", {"freshness_days": 7}).json()["results"]
    assert [r["title"] for r in found] == ["Edge"]


def test_countries_only_search_passes_countries_to_the_source_filter(user: User) -> None:
    CareerSearchProfile.objects.create(
        owner=user, name="Backend", target_titles=["Developer"], countries=["India"], is_default=True
    )
    query = start_search(user).query
    assert query["countries"] == ["India"]
    assert "countries" not in start_search(user, locations=["Pune"], keywords=["Developer"]).query
