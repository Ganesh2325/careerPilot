"""One focused test per stored search preference."""

from __future__ import annotations

from typing import Any

from ai.matching.preferences import CLASSIFICATION, employment_keys, evaluate, hard_filter_reason
from ai.matching.scoring import CandidateInput, Evidence, JobInput, score_job
from apps.agents.agents.common import candidate_from

DESCRIPTION = """We are a fintech product company.

Requirements
- Java and PostgreSQL

Nice to have
- Kafka
"""


def job(**kw: Any) -> JobInput:
    base: dict[str, Any] = {
        "id": "j",
        "title": "Backend Engineer",
        "description_text": DESCRIPTION,
        "company_name": "Acme Labs",
        "location_text": "Pune, India",
    }
    return JobInput(**{**base, **kw})


def candidate(**kw: Any) -> CandidateInput:
    return CandidateInput(**{"skills": {"Java": "f-java"}, **kw})


def status(j: JobInput, c: CandidateInput, key: str) -> str:
    return next(x.status for x in evaluate(j, c) if x.preference == key)


def test_every_preference_is_classified() -> None:
    assert set(CLASSIFICATION.values()) == {"hard", "soft", "eligibility", "expansion"}
    assert CLASSIFICATION["optional_skills"] == "soft"
    assert CLASSIFICATION["requires_sponsorship"] == "eligibility"


def test_excluded_technologies() -> None:
    assert "Java" in (hard_filter_reason(job(), candidate(excluded_technologies=("Java",))) or "")
    assert hard_filter_reason(job(title="COBOL Engineer"), candidate(excluded_technologies=("COBOL",)))
    # Named only as a nice-to-have, or only as part of a longer word: not filtered.
    assert hard_filter_reason(job(), candidate(excluded_technologies=("Kafka",))) is None
    assert hard_filter_reason(job(title="JavaScript Engineer", description_text=""),
                              candidate(excluded_technologies=("Java",))) is None  # fmt: skip
    unknown = job(description_text="")
    assert status(unknown, candidate(excluded_technologies=("PHP",)), "excluded_technologies") == "not_stated"


def test_required_skills_filter_and_coverage_without_becoming_candidate_skills() -> None:
    assert hard_filter_reason(job(), candidate(wanted_skills=("Rust",)))
    assert hard_filter_reason(job(description_text="Great team."), candidate(wanted_skills=("Rust",))) is None
    report = score_job(job(), candidate(skills={}, wanted_skills=("PostgreSQL", "Rust")))
    assert report["wanted_skills"] == {"covered": ["PostgreSQL"], "not_mentioned": ["Rust"]}
    assert "PostgreSQL" not in report["matched_skills"]
    assert "PostgreSQL" in report["missing_required_skills"]
    assert not any("PostgreSQL" in r for r in report["reasons_for"])
    built = candidate_from({}, {"required_skills": ["Rust"], "preferred_skills": ["Go"]})
    assert built.skills == {}


def test_optional_skills_only_adjust_score() -> None:
    plain, liked = score_job(job(), candidate()), score_job(job(), candidate(preferred_skills=("Kafka",)))
    assert liked["score"] > plain["score"]
    assert hard_filter_reason(job(), candidate(preferred_skills=("Rust",))) is None


def test_employment_types() -> None:
    wants = candidate(preferred_employment_types=("full_time",))
    assert hard_filter_reason(job(employment_type="Internship"), wants)
    assert hard_filter_reason(job(employment_type="full_time"), wants) is None
    assert hard_filter_reason(job(employment_type=None), wants) is None
    assert status(job(employment_type="Regular"), wants, "employment_types") == "not_stated"
    assert score_job(job(), wants)["employment"]["status"] == "not_stated"
    assert employment_keys("International permanent") == {"full_time"}


def test_work_modes() -> None:
    wants = candidate(preferred_work_modes=("remote",))
    assert hard_filter_reason(job(work_mode="onsite"), wants)
    assert hard_filter_reason(job(work_mode="unknown"), wants) is None
    prioritize = candidate(preferred_work_modes=("remote",), work_modes_are_priority=True)
    assert hard_filter_reason(job(work_mode="onsite"), prioritize) is None


def test_countries() -> None:
    wants = candidate(countries=("India",))
    assert hard_filter_reason(job(), wants) is None  # a known Indian city
    assert hard_filter_reason(job(location_text="Berlin, Germany"), wants)
    assert status(job(location_text="Springfield"), wants, "countries") == "not_stated"
    assert status(job(location_text="Join us"), wants, "countries") == "not_stated"
    assert hard_filter_reason(job(location_text="Remote - Worldwide", work_mode="remote"), wants) is None


def test_locations_are_reported() -> None:
    report = score_job(job(), candidate(preferred_locations=("Bengaluru",)))
    assert report["location"]["fit"] is False


def test_min_salary() -> None:
    wants = candidate(min_salary=1_200_000, salary_currency="INR")
    paid = {"salary_currency": "INR", "salary_period": "year"}
    assert hard_filter_reason(job(salary_max=900_000, **paid), wants)
    assert hard_filter_reason(job(salary_max=1_500_000, **paid), wants) is None
    assert hard_filter_reason(job(salary_min=900_000, **paid), wants) is None  # no maximum stated
    assert hard_filter_reason(job(salary_max=100_000, salary_currency="INR", salary_period="month"), wants) is None
    assert hard_filter_reason(job(salary_max=50_000, salary_currency="INR", salary_period="month"), wants)
    for other in (
        {"salary_max": 10, "salary_currency": "USD", "salary_period": "year"},
        {"salary_max": 10, "salary_currency": "INR", "salary_period": "hour"},
        {"salary_max": 10, "salary_currency": "INR"},
        {},
    ):
        assert hard_filter_reason(job(**other), wants) is None
        assert score_job(job(**other), wants)["salary"]["fit"] is None


def test_preferred_salary_is_soft() -> None:
    wants = candidate(preferred_salary=2_000_000, salary_currency="INR")
    low = job(salary_max=1_000_000, salary_currency="INR", salary_period="year")
    assert hard_filter_reason(low, wants) is None
    assert status(low, wants, "preferred_salary") == "mismatch"


def test_target_companies() -> None:
    liked = candidate(target_companies=("acme labs",))
    assert score_job(job(), liked)["preference_bonus"] == 3
    other = candidate(target_companies=("Globex",))
    assert score_job(job(), other)["preference_bonus"] == 0
    assert hard_filter_reason(job(), other) is None


def test_industries_and_company_categories() -> None:
    c = candidate(industries=("fintech",), company_categories=("product",))
    assert score_job(job(), c)["preference_bonus"] == 2
    unknown = candidate(industries=("healthcare",), company_categories=("startup",))
    assert status(job(), unknown, "industries") == "not_stated"
    assert status(job(), unknown, "company_categories") == "not_stated"
    assert hard_filter_reason(job(), unknown) is None


def test_experience_levels_are_soft() -> None:
    c = candidate(experience_levels=("fresher",))
    assert status(job(experience_min_years=6), c, "experience_levels") == "mismatch"
    assert status(job(experience_min_years=0), c, "experience_levels") == "match"
    assert status(job(), c, "experience_levels") == "not_stated"
    assert hard_filter_reason(job(experience_min_years=6), c) is None


def test_posting_freshness_reports_unknown_date() -> None:
    c = candidate(freshness_days=7)
    assert status(job(), c, "posting_freshness_days") == "not_stated"
    assert hard_filter_reason(job(), c) is None


def test_sponsorship_and_work_authorization_need_confirmation() -> None:
    c = candidate(requires_sponsorship=True, work_authorization="Indian citizen")
    items = score_job(job(), c)["eligibility_uncertainty"]
    assert len(items) == 2
    assert all(i.startswith("Needs your confirmation") for i in items)
    text = DESCRIPTION + "\nVisa sponsorship is available."
    assert score_job(job(description_text=text), candidate())["eligibility_uncertainty"]
    assert hard_filter_reason(job(description_text=text), c) is None
    assert score_job(job(), candidate())["eligibility_uncertainty"] == []


def test_project_evidence_and_covered_skills() -> None:
    c = candidate(projects=(Evidence("p", "Ledger service", "Ledger", ("Java",)),))
    report = score_job(job(), c)
    assert report["project_evidence"] == [{"fact_id": "p", "name": "Ledger", "skills": ["Java"]}]
    assert report["required_skills_covered"] == ["Java"]
    assert report["preferred_skills_covered"] == []


def test_unstated_location_is_not_called_a_mismatch() -> None:
    report = score_job(job(location_text=""), candidate(preferred_locations=("Pune",)))
    assert report["location"] == {"fit": None, "detail": "Location not stated by the posting."}
