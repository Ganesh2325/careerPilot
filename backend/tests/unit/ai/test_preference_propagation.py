"""Stored preferences travel from the profile through search and prefilter."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from ai.schemas.contracts import SearchIntent
from apps.agents.agents.discovery import PrefilterAgent
from apps.agents.agents.intake import PreferenceLoaderAgent
from apps.jobs.services import matches_query
from connectors.job_sources.base import NormalizedJob, SourceQuery

PROFILE = {
    "id": "p",
    "name": "Backend",
    "target_titles": ["Backend Developer"],
    "alternative_titles": ["API Engineer"],
    "locations": [],
    "countries": ["India"],
    "work_modes": ["remote"],
    "employment_types": ["full_time"],
    "experience_levels": ["fresher"],
    "required_skills": ["Java"],
    "optional_skills": ["Kafka"],
    "excluded_technologies": ["PHP"],
    "salary_currency": "INR",
    "min_salary": 100,
    "preferred_salary": 200,
    "industries": ["fintech"],
    "company_categories": ["product"],
    "posting_freshness_days": 7,
    "work_authorization": "x",
    "requires_sponsorship": False,
}


class Tools:
    def __init__(self, jobs: list[dict[str, Any]] | None = None) -> None:
        self.jobs = jobs or []

    def call(self, name: str, **_: Any) -> Any:
        if name == "jobs.read":
            return self.jobs
        return {"search_profile": PROFILE, "excluded_companies": ["BadCo"], "target_companies": ["Acme"]}


class Context:
    def __init__(self, intent: SearchIntent, jobs: list[dict[str, Any]] | None = None, **outputs: Any) -> None:
        self.intent, self.tools, self.outputs_, self.input, self.settings = intent, Tools(jobs), outputs, {}, {}
        self.workflow = type("W", (), {"search_profile_id": "p"})()

    def output_of(self, key: str) -> dict[str, Any]:
        return self.outputs_.get(key, {})


def load(intent: SearchIntent) -> dict[str, Any]:
    return PreferenceLoaderAgent().run(Context(intent)).output  # type: ignore[arg-type]


def test_profile_preferences_reach_criteria_and_search() -> None:
    out = load(SearchIntent())
    criteria, search = out["criteria"], out["search"]
    for key in ("countries", "excluded_technologies", "industries", "company_categories", "preferred_salary",
                "min_salary", "salary_currency", "employment_types", "experience_levels", "work_modes",
                "work_authorization", "requires_sponsorship"):  # fmt: skip
        assert criteria[key] == PROFILE[key], key
    assert criteria["target_companies"] == ["Acme"]
    assert criteria["company_exclude"] == ["BadCo"]
    assert criteria["required_skills"] == ["Java"]
    assert criteria["preferred_skills"] == ["Kafka"]
    assert criteria["freshness_days"] == 7
    assert search["keywords"] == ["Backend Developer", "API Engineer", "Java"]
    assert search["locations"][:2] == ["India", "Remote"]
    assert "Pune" in search["locations"]


def test_request_matching_the_profile_keeps_alternative_titles() -> None:
    out = load(SearchIntent(roles=["Backend Developer"]))
    assert "API Engineer" in out["search"]["keywords"]
    other = load(SearchIntent(roles=["Data Analyst"]))
    assert "API Engineer" not in other["search"]["keywords"]


def test_prefilter_states_a_reason_and_keeps_unknowns() -> None:
    criteria = load(SearchIntent())["criteria"]

    def listing(i: str, **kw: Any) -> dict[str, Any]:
        base = {
            "id": i, "title": "Backend Developer", "company_name": "Acme", "company_key": "acme",
            "description_text": "Requirements\n- Java", "location_text": "Pune, India", "work_mode": "unknown",
            "employment_type": None, "posted_at": None, "status": "active", "user_state": "discovered",
        }  # fmt: skip
        return {**base, **kw}

    jobs = [
        listing("unknown"),
        listing("company", company_name="BadCo", company_key="badco"),
        listing("tech", description_text="Requirements\n- Java and PHP"),
        listing("type", employment_type="Internship"),
        listing("mode", work_mode="onsite"),
        listing("old", posted_at=datetime(2000, 1, 1, tzinfo=UTC).isoformat()),
        listing("salary", salary_max=10, salary_currency="INR", salary_period="year"),
        listing("skills", description_text="Requirements\n- Ruby"),
    ]
    ctx = Context(SearchIntent(), jobs, deduplicate={"candidates": []}, load_preferences={"criteria": criteria})
    out = PrefilterAgent().run(ctx).output  # type: ignore[arg-type]
    assert out["kept"] == ["unknown"]
    assert {f["job_id"] for f in out["filtered_out"]} == {j["id"] for j in jobs} - {"unknown"}
    assert all(f["reason"] for f in out["filtered_out"])
    assert any("posting date" in note for note in out["limitations"])


@pytest.mark.parametrize(("posted", "kept"), [(None, True), (datetime(2000, 1, 1, tzinfo=UTC), False)])
def test_source_freshness_filter_keeps_undated_postings(posted: datetime | None, kept: bool) -> None:
    item = NormalizedJob(source_key="mock", external_id="1", title="Dev", company_name="A", posted_at=posted)
    assert matches_query(item, SourceQuery(freshness_days=7), datetime.now(UTC)) is kept


@pytest.mark.parametrize(("message", "soft"), [("Prioritize remote jobs", True), ("Find remote jobs", False)])
def test_prioritized_work_mode_is_not_a_hard_filter(message: str, soft: bool) -> None:
    ctx = Context(SearchIntent(work_modes=["remote"]))
    ctx.workflow.user_message = message
    out = PreferenceLoaderAgent().run(ctx).output  # type: ignore[arg-type]
    assert out["criteria"]["work_modes_are_priority"] is soft
