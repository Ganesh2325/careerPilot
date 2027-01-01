"""Helpers shared by several agents: candidate input for scoring, shortlist selection, location checks."""

from __future__ import annotations

from datetime import UTC, date
from typing import Any

from ai.matching.preferences import MISMATCH, location_status
from ai.matching.scoring import CandidateInput, Evidence, JobInput, canonical_skill
from apps.jobs.dedup import normalize_company
from common.skills import find_skills_in_text


def candidate_from(profile: dict[str, Any], criteria: dict[str, Any]) -> CandidateInput:
    skills = {canonical_skill(s["name"]): s["fact_id"] for s in profile.get("skills") or [] if s.get("name")}
    experience = tuple(
        Evidence(
            fact_id=e["fact_id"],
            name=" ".join(x for x in (e.get("title"), e.get("organization")) if x),
            text=" ".join(e.get("bullets") or []),
            skills=tuple(m.skill.name for m in find_skills_in_text(" ".join(e.get("bullets") or []))),
        )
        for e in profile.get("experience") or []
    )
    projects = tuple(
        Evidence(
            fact_id=p["fact_id"],
            name=p.get("name") or "",
            text=" ".join(p.get("bullets") or []),
            skills=tuple(p.get("technologies") or [])
            + tuple(m.skill.name for m in find_skills_in_text(" ".join(p.get("bullets") or []))),
        )
        for p in profile.get("projects") or []
    )
    return CandidateInput(
        skills=skills,
        experience_months=profile.get("experience_months"),
        experience=experience,
        projects=projects,
        preferred_locations=tuple(criteria.get("locations") or ()),
        preferred_work_modes=tuple(criteria.get("work_modes") or ()),
        preferred_employment_types=tuple(criteria.get("employment_types") or ()),
        preferred_skills=tuple(criteria.get("preferred_skills") or ()),
        min_salary=criteria.get("min_salary"),
        salary_currency=criteria.get("salary_currency"),
        work_authorization=criteria.get("work_authorization") or "",
        requires_sponsorship=criteria.get("requires_sponsorship"),
        wanted_skills=tuple(criteria.get("required_skills") or ()),
        excluded_technologies=tuple(criteria.get("excluded_technologies") or ()),
        countries=tuple(criteria.get("countries") or ()),
        target_companies=tuple(criteria.get("target_companies") or ()),
        industries=tuple(criteria.get("industries") or ()),
        company_categories=tuple(criteria.get("company_categories") or ()),
        experience_levels=tuple(criteria.get("experience_levels") or ()),
        preferred_salary=criteria.get("preferred_salary"),
        freshness_days=criteria.get("freshness_days"),
        work_modes_are_priority=bool(criteria.get("work_modes_are_priority")),
        excluded_companies=tuple(normalize_company(c) for c in criteria.get("company_exclude") or []),
    )


def job_from(job: dict[str, Any]) -> JobInput:
    return JobInput(
        id=job["id"],
        title=job["title"],
        description_text=job.get("description_text") or "",
        skills=tuple(job.get("skills") or ()),
        experience_min_years=job.get("experience_min_years"),
        experience_max_years=job.get("experience_max_years"),
        location_text=job.get("location_text") or "",
        work_mode=job.get("work_mode") or "unknown",
        employment_type=job.get("employment_type"),
        salary_min=job.get("salary_min"),
        salary_max=job.get("salary_max"),
        salary_currency=job.get("salary_currency"),
        salary_period=job.get("salary_period"),
        company_name=job.get("company_name") or "",
        posted_at=job.get("posted_at"),
        company_keys=tuple(k for k in (job.get("company_key"), normalize_company(job.get("company_name") or "")) if k),
    )


def candidate_skill_names(profile: dict[str, Any]) -> set[str]:
    """Skills the verified profile supports: listed skills, project technologies, and skills named in
    verified experience and project bullets. Matching and QA must use the same set, or QA flags
    explanations that cite skills the matcher legitimately found in a bullet."""
    names = {canonical_skill(s["name"]) for s in profile.get("skills") or [] if s.get("name")}
    for p in profile.get("projects") or []:
        names |= {canonical_skill(t) for t in p.get("technologies") or []}
    for entry in [*(profile.get("experience") or []), *(profile.get("projects") or [])]:
        names |= {m.skill.name for m in find_skills_in_text(" ".join(entry.get("bullets") or []))}
    return names


def location_ok(job: dict[str, Any], wanted: list[str]) -> bool:
    """Not a known mismatch: an unstated location passes."""
    return not wanted or location_status(job.get("location_text") or "", job.get("work_mode") or "", wanted) != MISMATCH


def utc_date(now: Any) -> date:
    return now.astimezone(UTC).date()


def shortlist_size(settings: dict[str, Any], target_count: int | None) -> int:
    cap = int(settings.get("max_shortlist") or 15)
    return min(cap, target_count) if target_count else cap


def select_shortlist(scored: list[dict[str, Any]], *, min_score: int, size: int) -> list[dict[str, Any]]:
    """Highest scores first, ties by job id so the result is deterministic. Eligibility-unclear jobs stay
    in (flagged), because only the user can answer the eligibility question."""
    eligible = [s for s in scored if s["score"] >= min_score]
    return sorted(eligible, key=lambda s: (-s["score"], s["job_id"]))[:size]
