"""What CareerPilot may state for the user: standard answers and cover letter facts.

Answers come only from verified facts or values the user typed (account, profile, search
preferences). Nothing is copied from earlier applications and nothing is guessed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from apps.agents.tools import experience_months
from apps.preferences.models import CareerSearchProfile
from apps.profiles.models import FactType
from apps.profiles.services import get_profile
from apps.resumes.generation import verified_facts
from apps.resumes.tailoring import extract_job_keywords

from .cover_letter import LetterContext, LetterFact

VERIFIED, USER, NONE = "verified_profile", "user", "none"


@dataclass(frozen=True)
class Value:
    text: str = ""
    source: str = NONE
    fact_ids: list[str] = field(default_factory=list)


def search_profile_for(user: Any, search_profile_id: Any = None) -> CareerSearchProfile | None:
    profiles = CareerSearchProfile.objects.for_user(user)
    found = profiles.filter(pk=search_profile_id).first() if search_profile_id else None
    return found or profiles.filter(is_active=True).order_by("-is_default", "name").first()


def _typed(value: Any) -> Value:
    text = str(value or "").strip()
    return Value(text, USER) if text else Value()


def standard_values(user: Any, *, search_profile_id: Any = None) -> dict[str, Value]:
    """The value of every standard question that has one."""
    profile = get_profile(user)
    facts = verified_facts(user)
    preferences = search_profile_for(user, search_profile_id)

    def fact_value(fact_type: str, key: str = "value", **match: str) -> Value | None:
        for fact in facts:
            if fact.type == fact_type and all(fact.payload.get(k) == v for k, v in match.items()):
                text = str(fact.payload.get(key) or "").strip()
                if text:
                    return Value(text, VERIFIED, [fact.id])
        return None

    values = {
        "full_name": fact_value(FactType.CONTACT_NAME) or _typed(user.full_name),
        "email": fact_value(FactType.CONTACT_EMAIL) or _typed(user.email),
        "phone": fact_value(FactType.CONTACT_PHONE) or _typed(profile.phone),
        "location": _typed(profile.location),
    }
    for kind in ("linkedin", "github", "portfolio"):
        values[kind] = fact_value(FactType.LINK, "url", kind=kind) or Value()

    experience = [f for f in facts if f.type == FactType.EXPERIENCE and not f.payload.get("is_internship")]
    months = experience_months([f.payload for f in experience])
    if months is not None:
        years = f"{months / 12:.1f}".removesuffix(".0")
        values["years_experience"] = Value(years, VERIFIED, [f.id for f in experience])
    elif profile.experience_level == "fresher" and profile.experience_level_source == "user":
        values["years_experience"] = Value("0", USER)

    if preferences is not None:
        values["work_authorization"] = _typed(preferences.work_authorization)
        if preferences.requires_sponsorship is not None:
            values["visa_sponsorship"] = Value("Yes" if preferences.requires_sponsorship else "No", USER)
        if preferences.notice_period_days is not None:
            values["notice_period"] = Value(f"{preferences.notice_period_days} days", USER)
        if preferences.preferred_salary is not None:
            amount = f"{preferences.salary_currency} {preferences.preferred_salary} per year".strip()
            values["expected_salary"] = Value(amount, USER)
    return {key: value for key, value in values.items() if value.text}


def _letter_fact(fact: Any) -> LetterFact | None:
    p = fact.payload
    join = lambda *parts: " ".join(str(x) for x in parts if x)  # noqa: E731
    bullets = [str(b) for b in p.get("bullets") or []]
    if fact.type == FactType.SKILL:
        return LetterFact(fact.id, "skill", str(p.get("name") or ""), name=str(p.get("name") or ""))
    if fact.type == FactType.EXPERIENCE:
        title, org = str(p.get("title") or ""), str(p.get("organization") or "")
        text = join(title, org, p.get("location"), p.get("start"), p.get("end"), *bullets)
        return LetterFact(fact.id, "experience", text, title=title, organization=org)
    if fact.type == FactType.PROJECT:
        name, used = str(p.get("name") or ""), tuple(str(t) for t in p.get("technologies") or [])
        return LetterFact(fact.id, "project", join(name, *used, *bullets), name=name, technologies=used)
    if fact.type == FactType.EDUCATION:
        name = " at ".join(str(x) for x in (p.get("degree"), p.get("institution")) if x)
        text = join(name, p.get("start"), p.get("end"), p.get("grade"), *(p.get("details") or []))
        return LetterFact(fact.id, "education", text, name=name)
    if fact.type == FactType.CERTIFICATION:
        name = str(p.get("name") or "")
        return LetterFact(fact.id, "certification", join(name, p.get("issuer"), p.get("date")), name=name)
    if fact.type in (FactType.SUMMARY, FactType.ACHIEVEMENT):
        return LetterFact(fact.id, str(fact.type), str(p.get("text") or ""))
    return None  # contact details and links are not letter content


def letter_context(user: Any, application: Any) -> LetterContext:
    facts = [f for f in (_letter_fact(x) for x in verified_facts(user)) if f is not None]
    location = get_profile(user).location
    if location:
        facts.append(LetterFact("profile-location", "location", location))
    name = standard_values(user).get("full_name", Value()).text
    job = application.job
    description = job.description_text if job else ""
    skills = list(job.skills or []) if job else []
    keywords = extract_job_keywords(application.job_title, description, skills)
    return LetterContext(
        candidate_name=name,
        job_title=application.job_title,
        company_name=application.company_name,
        facts=tuple(facts),
        keywords=tuple(k for k, _ in keywords.all()),
        job_description=description,
    )
