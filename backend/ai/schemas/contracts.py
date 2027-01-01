"""Contracts for LLM-facing agent boundaries: dataclasses plus the JSON Schemas they are validated against.

Each schema has a ``title``; the mock provider dispatches on it. Every property is required (lists may
be empty, scalars may be null) so a model's output has one predictable shape.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .validate import ValidationFailed, check_schema, ensure_valid

OUTCOMES = (
    "discover",
    "match",
    "tailor_resumes",
    "prepare_applications",
    "find_contacts",
    "draft_outreach",
    "interview_prep",
)
WORK_MODES = ("remote", "hybrid", "onsite")
EXPERIENCE_LEVELS = ("fresher", "early_career", "mid_level", "senior")


def _strings(max_items: int, max_length: int = 120) -> dict[str, Any]:
    return {"type": "array", "maxItems": max_items, "items": {"type": "string", "maxLength": max_length}}


def _enum_list(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "array", "maxItems": len(values), "items": {"type": "string", "enum": list(values)}}


SEARCH_INTENT_SCHEMA: dict[str, Any] = {
    "title": "SearchIntent",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "roles": _strings(10, 100),
        "alternative_roles": _strings(10, 100),
        "locations": _strings(15, 80),
        "work_modes": _enum_list(WORK_MODES),
        "experience_levels": _enum_list(EXPERIENCE_LEVELS),
        "max_years_experience": {"type": ["integer", "null"], "minimum": 0, "maximum": 40},
        "freshness_days": {"type": ["integer", "null"], "minimum": 1, "maximum": 365},
        "target_count": {"type": ["integer", "null"], "minimum": 1, "maximum": 200},
        "company_include": _strings(20, 150),
        "company_exclude": _strings(20, 150),
        "skip_applied": {"type": "boolean"},
        "required_skills": _strings(30, 80),
        "preferred_skills": _strings(30, 80),
        "outcomes": _enum_list(OUTCOMES),
        "notes": _strings(10, 200),
    },
    "required": [
        "roles",
        "alternative_roles",
        "locations",
        "work_modes",
        "experience_levels",
        "max_years_experience",
        "freshness_days",
        "target_count",
        "company_include",
        "company_exclude",
        "skip_applied",
        "required_skills",
        "preferred_skills",
        "outcomes",
        "notes",
    ],
}

MATCH_EXPLANATION_SCHEMA: dict[str, Any] = {
    "title": "MatchExplanation",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "summary": {"type": "string", "maxLength": 600},
        "reasons_for": _strings(5, 300),
        "reasons_against": _strings(5, 300),
        "cited_fact_ids": _strings(20, 64),
        "cited_job_requirements": _strings(10, 200),
    },
    "required": ["summary", "reasons_for", "reasons_against", "cited_fact_ids", "cited_job_requirements"],
}

REPORT_NARRATIVE_SCHEMA: dict[str, Any] = {
    "title": "ReportNarrative",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "headline": {"type": "string", "maxLength": 160},
        "overview": {"type": "string", "maxLength": 1200},
        "recommendations": _strings(6, 300),
    },
    "required": ["headline", "overview", "recommendations"],
}

# Rephrased resume bullets. Only bullet ids and new text; code validates every rewrite.
RESUME_REWRITES_SCHEMA: dict[str, Any] = {
    "title": "ResumeRewrites",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "rewrites": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "bullet_id": {"type": "string", "maxLength": 80},
                    "text": {"type": "string", "maxLength": 300},
                },
                "required": ["bullet_id", "text"],
            },
        }
    },
    "required": ["rewrites"],
}

# An AI-drafted cover letter. Code validates the text against the verified facts before it is used.
COVER_LETTER_SCHEMA: dict[str, Any] = {
    "title": "CoverLetterDraft",
    "type": "object",
    "additionalProperties": False,
    "properties": {"text": {"type": "string", "maxLength": 3000}},
    "required": ["text"],
}

SCHEMAS: dict[str, dict[str, Any]] = {
    s["title"]: s
    for s in (
        SEARCH_INTENT_SCHEMA,
        MATCH_EXPLANATION_SCHEMA,
        REPORT_NARRATIVE_SCHEMA,
        RESUME_REWRITES_SCHEMA,
        COVER_LETTER_SCHEMA,
    )
}
for _schema in SCHEMAS.values():
    check_schema(_schema)


class ContractError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _validated(data: Any, schema: dict[str, Any]) -> dict[str, Any]:
    try:
        ensure_valid(data, schema)
    except ValidationFailed as exc:
        raise ContractError(exc.errors) from exc
    assert isinstance(data, dict)  # noqa: S101 - guaranteed by the schema's top-level type
    return data


def _dedupe(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for value in values:
        text = " ".join(str(value).split())
        if text and text.lower() not in seen:
            seen[text.lower()] = text
    return list(seen.values())


@dataclass
class SearchIntent:
    roles: list[str] = field(default_factory=list)
    alternative_roles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    experience_levels: list[str] = field(default_factory=list)
    max_years_experience: int | None = None
    freshness_days: int | None = None
    target_count: int | None = None
    company_include: list[str] = field(default_factory=list)
    company_exclude: list[str] = field(default_factory=list)
    skip_applied: bool = False
    required_skills: list[str] = field(default_factory=list)
    preferred_skills: list[str] = field(default_factory=list)
    outcomes: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> SearchIntent:
        clean = _validated(data, SEARCH_INTENT_SCHEMA)
        intent = cls(**{k: clean[k] for k in SEARCH_INTENT_SCHEMA["properties"]})
        return intent.normalized()

    def normalized(self) -> SearchIntent:
        """Trim and de-duplicate lists; ``discover`` and ``match`` are always part of a search, and preparing
        applications includes tailoring resumes for them."""
        wanted = {*self.outcomes, "discover", "match"}
        if "prepare_applications" in wanted:
            wanted.add("tailor_resumes")
        outcomes = [o for o in OUTCOMES if o in wanted]
        return SearchIntent(
            roles=_dedupe(self.roles),
            alternative_roles=[
                r for r in _dedupe(self.alternative_roles) if r.lower() not in {x.lower() for x in self.roles}
            ],
            locations=_dedupe(self.locations),
            work_modes=[m for m in WORK_MODES if m in self.work_modes],
            experience_levels=[e for e in EXPERIENCE_LEVELS if e in self.experience_levels],
            max_years_experience=self.max_years_experience,
            freshness_days=self.freshness_days,
            target_count=self.target_count,
            company_include=_dedupe(self.company_include),
            company_exclude=_dedupe(self.company_exclude),
            skip_applied=self.skip_applied,
            required_skills=_dedupe(self.required_skills),
            preferred_skills=_dedupe(self.preferred_skills),
            outcomes=outcomes,
            notes=_dedupe(self.notes),
        )


@dataclass
class MatchExplanation:
    summary: str
    reasons_for: list[str]
    reasons_against: list[str]
    cited_fact_ids: list[str]
    cited_job_requirements: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> MatchExplanation:
        clean = _validated(data, MATCH_EXPLANATION_SCHEMA)
        return cls(**{k: clean[k] for k in MATCH_EXPLANATION_SCHEMA["properties"]})


@dataclass
class ReportNarrative:
    headline: str
    overview: str
    recommendations: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Any) -> ReportNarrative:
        clean = _validated(data, REPORT_NARRATIVE_SCHEMA)
        return cls(**{k: clean[k] for k in REPORT_NARRATIVE_SCHEMA["properties"]})
