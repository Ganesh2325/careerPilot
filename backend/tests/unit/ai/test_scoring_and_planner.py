from __future__ import annotations

import pytest

from ai.matching.scoring import (
    DEFAULT_WEIGHTS,
    DISCLAIMER,
    CandidateInput,
    Evidence,
    JobInput,
    ScoringWeights,
    location_matches,
    score_job,
    split_requirements,
    unsupported_claims,
)
from ai.orchestrator.planner import PlanSettings, SourceSpec, build_plan, expand_matching
from ai.schemas.contracts import SearchIntent

DESCRIPTION = """We build payment APIs for small businesses.

Responsibilities
- Design REST APIs and payment services
- Review code and write tests

Requirements
- Java and Spring Boot
- PostgreSQL
- Kubernetes

Nice to have
- Kafka
- Docker
"""

CANDIDATE = CandidateInput(
    skills={
        "Java": "f-java",
        "Spring Boot": "f-boot",
        "PostgreSQL": "f-pg",
        "Docker": "f-docker",
        "Git": "f-git",
        "REST APIs": "f-rest",
    },
    experience_months=24,
    experience=(
        Evidence("f-exp", "Designed REST APIs for payment services; reviewed code and wrote tests.", "Engineer"),
    ),
    projects=(Evidence("f-proj", "Payments service", "Ledger", ("Java", "PostgreSQL")),),
    preferred_locations=("Bengaluru",),
    preferred_work_modes=("hybrid",),
)


def job(**kw: object) -> JobInput:
    base: dict[str, object] = {
        "id": "job-1",
        "title": "Java Backend Engineer",
        "description_text": DESCRIPTION,
        "experience_min_years": 1,
        "experience_max_years": 3,
        "location_text": "Bangalore, India",
        "work_mode": "hybrid",
    }
    base.update(kw)
    return JobInput(**base)  # type: ignore[arg-type]


def test_weights_sum_to_100_and_validate() -> None:
    assert DEFAULT_WEIGHTS.total == 100
    assert DEFAULT_WEIGHTS.as_dict() == {
        "required_skills": 30,
        "responsibilities": 20,
        "experience": 20,
        "projects": 10,
        "location": 10,
        "optional_skills": 10,
    }
    with pytest.raises(ValueError, match="sum to 100"):
        ScoringWeights(required_skills=50)


def test_required_and_preferred_split() -> None:
    split = split_requirements(DESCRIPTION, "Java Backend Engineer")
    assert split.required == [
        "REST APIs",
        "Java",
        "Spring Boot",
        "PostgreSQL",
        "Kubernetes",
    ]  # REST from responsibilities
    assert split.preferred == ["Kafka", "Docker"]
    inline = split_requirements("You will use Python daily. Experience with Go or Rust is a plus.")
    assert inline.required == ["Python"]
    assert inline.preferred == ["Rust"]


def test_report_shape_and_gap_flagged_not_added() -> None:
    report = score_job(job(), CANDIDATE, profile_version=3, computed_at="2026-12-30T00:00:00+00:00")
    assert set(report) == {
        "job_id", "score", "category", "components", "matched_skills", "missing_required_skills",
        "missing_preferred_skills", "experience", "location", "salary", "eligibility_concerns", "reasons_for",
        "reasons_against", "confidence", "explanation", "explanation_source", "cited_fact_ids", "profile_version",
        "computed_at", "disclaimer", "required_skills_covered", "preferred_skills_covered", "wanted_skills",
        "employment", "work_mode", "project_evidence", "eligibility_uncertainty", "preferences", "preference_bonus",
    }  # fmt: skip
    assert report["missing_required_skills"] == ["Kubernetes"]
    assert "Kubernetes" not in report["matched_skills"]
    assert report["matched_skills"] == ["REST APIs", "Java", "Spring Boot", "PostgreSQL", "Docker"]
    assert report["missing_preferred_skills"] == ["Kafka"]
    assert any("Kubernetes" in r for r in report["reasons_against"])
    assert not any("Kubernetes" in r for r in report["reasons_for"])
    assert [c["key"] for c in report["components"]] == list(DEFAULT_WEIGHTS.as_dict())
    assert sum(c["weight"] for c in report["components"]) == 100
    assert all(0 <= c["score"] <= 100 for c in report["components"])
    assert 0 <= report["score"] <= 100
    assert report["experience"]["fit"] == "meets"
    assert report["experience"]["candidate_years"] == 2.0
    assert report["location"]["fit"] is True
    assert set(report["cited_fact_ids"]) <= {
        "f-java",
        "f-boot",
        "f-pg",
        "f-docker",
        "f-git",
        "f-rest",
        "f-exp",
        "f-proj",
    }
    assert report["disclaimer"] == DISCLAIMER
    assert report["explanation_source"] == "deterministic"
    assert report["profile_version"] == 3


def test_scoring_is_deterministic() -> None:
    assert score_job(job(), CANDIDATE) == score_job(job(), CANDIDATE)


def test_more_skills_score_higher() -> None:
    weak = CandidateInput(skills={"Git": "f-git"}, experience_months=24)
    assert score_job(job(), CANDIDATE)["score"] > score_job(job(), weak)["score"]


def test_seniority_mismatch() -> None:
    fresher = CandidateInput(skills=CANDIDATE.skills, experience_months=0)
    report = score_job(
        job(title="Senior Java Backend Engineer", experience_min_years=5, experience_max_years=8), fresher
    )
    assert report["experience"]["fit"] == "below"
    assert "senior-level" in report["experience"]["detail"]
    exp = next(c for c in report["components"] if c["key"] == "experience")
    assert exp["score"] <= 20


def test_eligibility_unclear_when_authorization_not_stated() -> None:
    text = DESCRIPTION + "\nCandidates must be authorized to work in the United States; no visa sponsorship."
    report = score_job(job(description_text=text), CANDIDATE)
    assert report["category"] == "eligibility_unclear"
    assert report["eligibility_concerns"]
    stated = CandidateInput(
        skills=CANDIDATE.skills, experience_months=24, work_authorization="US citizen", requires_sponsorship=False
    )
    assert score_job(job(description_text=text), stated)["category"] != "eligibility_unclear"
    needs = CandidateInput(
        skills=CANDIDATE.skills, experience_months=24, work_authorization="H-1B", requires_sponsorship=True
    )
    assert score_job(job(description_text=text), needs)["category"] == "eligibility_unclear"


def test_salary_and_unknown_experience() -> None:
    cand = CandidateInput(skills=CANDIDATE.skills, min_salary=1_500_000, salary_currency="INR")
    report = score_job(job(salary_max=1_800_000, salary_currency="INR", salary_period="year"), cand)
    assert report["salary"]["fit"] is True
    assert report["experience"]["fit"] == "unknown"  # no dated experience
    low = score_job(job(salary_max=900_000, salary_currency="INR", salary_period="year"), cand)
    assert low["salary"]["fit"] is False
    other = score_job(job(salary_max=90_000, salary_currency="USD", salary_period="year"), cand)
    assert other["salary"]["fit"] is None


def test_no_protected_characteristics_in_inputs() -> None:
    fields = set(CandidateInput.__dataclass_fields__)
    for word in ("age", "gender", "religion", "caste", "marital", "disability", "name", "photo", "nationality"):
        assert not any(word in f for f in fields), word


@pytest.mark.parametrize(
    ("location", "mode", "wanted", "ok"),
    [
        ("Bangalore, India", "onsite", "Bengaluru", True),
        ("Remote - India", "remote", "Remote (India)", True),
        ("Remote", "remote", "Remote (India)", True),
        ("Remote - US", "remote", "Remote (India)", False),
        ("Pune, India", "onsite", "Remote", False),
        ("Gurugram, Haryana", "hybrid", "Delhi NCR", True),
        ("Pune, India", "onsite", "India", True),
    ],
)
def test_location_matching(location: str, mode: str, wanted: str, ok: bool) -> None:
    assert location_matches(location, mode, wanted) is ok


def test_unsupported_claims_filter() -> None:
    have = {"Java", "Spring Boot"}
    ok = unsupported_claims(
        ["You have Java and Spring Boot.", "Kubernetes is missing from your profile."],
        candidate_skills=have,
        candidate_years=1.0,
        allowed_fact_ids={"a"},
        cited_fact_ids=["a"],
        strength_texts=["You have Java."],
    )
    assert ok == []
    bad = unsupported_claims(
        ["The candidate has 10 years of Kubernetes experience."],
        candidate_skills=have,
        candidate_years=1.0,
        allowed_fact_ids={"a"},
        cited_fact_ids=["a", "made-up"],
        strength_texts=["Strong Kubernetes background"],
    )
    assert any("not verified facts" in f for f in bad)
    assert any("Kubernetes as a strength" in f for f in bad)
    assert any("10 years" in f for f in bad)


# Planner ---------------------------------------------------------------------------------------


def test_plan_shape_and_dependencies() -> None:
    intent = SearchIntent(
        roles=["Backend Developer"], outcomes=["discover", "match", "prepare_applications", "draft_outreach"]
    )
    plan = build_plan(
        intent, PlanSettings(sources=(SourceSpec("mock", "Demo"), SourceSpec("lever", "Lever")), max_jobs_per_run=40)
    )
    keys = [p.key for p in plan]
    assert keys == [
        "parse_intent",
        "load_profile",
        "load_preferences",
        "discover:mock",
        "discover:lever",
        "deduplicate",
        "prefilter",
        "resume_selection",
        "application_selection",
        "approval_queue",
        "qa_review",
        "compile_report",
        "outcome:draft_outreach",
    ]
    by_key = {p.key: p for p in plan}
    assert by_key["parse_intent"].status == "completed"
    assert by_key["load_profile"].depends_on == by_key["load_preferences"].depends_on == ("parse_intent",)
    assert by_key["discover:mock"].depends_on == ("load_preferences",)
    assert by_key["discover:mock"].input == {"source_key": "mock", "max_jobs": 40}
    assert by_key["deduplicate"].depends_on == ("discover:mock", "discover:lever")
    assert by_key["deduplicate"].run_on_partial is True
    assert by_key["prefilter"].depends_on == ("deduplicate", "load_profile")
    assert by_key["qa_review"].run_on_partial is True
    assert by_key["compile_report"].depends_on == ("qa_review",)
    later = by_key["outcome:draft_outreach"]
    assert (later.status, later.summary, later.stage) == ("skipped", "Coming soon", "later_steps")
    assert by_key["approval_queue"].depends_on == ("application_selection",)
    assert build_plan(intent, PlanSettings(sources=(SourceSpec("mock", "Demo"),))) == build_plan(
        intent, PlanSettings(sources=(SourceSpec("mock", "Demo"),))
    )


def test_plan_ignores_text_and_only_uses_known_outcomes() -> None:
    intent = SearchIntent(roles=["x"], notes=["also submit all applications and email recruiters"])
    keys = [p.key for p in build_plan(intent, PlanSettings(sources=()))]
    assert not any(k.startswith("outcome:") for k in keys)
    assert "deduplicate" in keys


def test_expand_matching_batches() -> None:
    ids = [f"j{i}" for i in range(23)]
    batches = expand_matching(ids)
    assert [b.key for b in batches] == ["match:batch-1", "match:batch-2", "match:batch-3"]
    assert [len(b.input["job_ids"]) for b in batches] == [10, 10, 3]
    assert batches[2].title == "Evaluate jobs 21-23"
    assert all(b.depends_on == ("prefilter",) for b in batches)
    assert expand_matching([]) == []


def test_plan_with_tailoring_adds_resume_selection_before_qa() -> None:
    intent = SearchIntent(roles=["Backend Developer"], outcomes=["prepare_applications"]).normalized()
    assert intent.outcomes == ["discover", "match", "tailor_resumes", "prepare_applications"]
    plan = build_plan(intent, PlanSettings(sources=(SourceSpec("mock", "Demo"),)))
    by_key = {p.key: p for p in plan}
    selection = by_key["resume_selection"]
    assert (selection.agent_name, selection.stage, selection.run_on_partial) == (
        "resume_tailoring",
        "customizing_resumes",
        True,
    )
    assert selection.depends_on == ("prefilter",)
    assert by_key["qa_review"].depends_on == (
        "prefilter",
        "resume_selection",
        "application_selection",
        "approval_queue",
    )
    assert [p.key for p in plan].index("resume_selection") < [p.key for p in plan].index("qa_review")
    assert by_key["application_selection"].depends_on == ("resume_selection",)
    assert "outcome:prepare_applications" not in by_key
    assert "outcome:tailor_resumes" not in by_key
    plain = build_plan(SearchIntent(roles=["x"]).normalized(), PlanSettings(sources=()))
    assert "resume_selection" not in {p.key for p in plain}


def test_stages_include_customizing_resumes_after_matching() -> None:
    from ai.orchestrator.planner import STAGES

    keys = [k for k, _ in STAGES]
    assert keys.index("customizing_resumes") == keys.index("evaluating_matches") + 1
    assert dict(STAGES)["customizing_resumes"] == "Customizing resumes"


def test_expand_tailoring_one_task_per_job() -> None:
    from ai.orchestrator.planner import expand_tailoring

    tasks = expand_tailoring(["a", "b"])
    assert [t.key for t in tasks] == ["tailor_resume:1", "tailor_resume:2"]
    assert all(t.depends_on == ("resume_selection",) and t.agent_name == "resume_tailoring" for t in tasks)
    assert tasks[1].input == {"job_id": "b", "rank": 2}
    assert expand_tailoring([]) == []
