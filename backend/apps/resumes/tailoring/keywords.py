"""Job keywords and their coverage by the candidate's profile, the master document, and the tailored one.

Keywords are canonical skill names from ``common.skills`` found in the job's title, listed skills, and
description, split into required and preferred with the Phase 3 scorer's rules
(``ai.matching.scoring.split_requirements``). Free text is never used as a keyword, so text in a job
posting cannot reach the rephrasing prompt through this list.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ai.matching.scoring import split_requirements
from common.skills import find_skills_in_text, lookup_skill

from ..rendering.document import ResumeDocument
from .master import Fact, canonical

STUFFING_WARN = 4  # more occurrences of one keyword than this is a warning
STUFFING_BLOCK = 6  # more than this blocks, when tailoring made it worse than the master


@dataclass(frozen=True)
class JobKeywords:
    required: tuple[str, ...] = ()
    preferred: tuple[str, ...] = ()

    def weights(self) -> dict[str, int]:
        """Required keywords weigh 2, preferred 1."""
        out = dict.fromkeys(self.preferred, 1)
        out.update(dict.fromkeys(self.required, 2))
        return out

    def all(self) -> list[tuple[str, str]]:
        return [*((k, "required") for k in self.required), *((k, "preferred") for k in self.preferred)]


def extract_job_keywords(title: str, description_text: str, skills: Iterable[str] = ()) -> JobKeywords:
    split = split_requirements(description_text or "", title or "", tuple(skills))
    required = tuple(dict.fromkeys(split.required))
    preferred = tuple(k for k in dict.fromkeys(split.preferred) if k not in required)
    return JobKeywords(required=required, preferred=preferred)


def skills_in_text(text: str) -> set[str]:
    return {m.skill.name for m in find_skills_in_text(text)}


def claims_text(document: ResumeDocument) -> str:
    """The document's statements about the candidate: everything except contact details and URLs."""
    parts = [document.summary.text] if document.summary else []
    for section, item in document.items():
        # Skills items show their tags; project tags repeat the subheading, so they are not added twice.
        parts += [item.heading, item.subheading or "", item.meta or ""]
        parts += [", ".join(item.tags) if section.key == "skills" else ""]
        parts += [b.text for b in item.bullets]
    return "\n".join(p for p in parts if p)


def document_skills(document: ResumeDocument) -> set[str]:
    """Canonical skills a reader (or an ATS) finds in the document's claims (contact links excluded)."""
    found = skills_in_text(claims_text(document))
    for _, item in document.items():
        found |= {canonical(tag) for tag in item.tags}
    return found


def _fact_texts(fact: Fact) -> list[str]:
    p = fact.payload or {}
    texts: list[str] = []
    for key in ("value", "text", "title", "organization", "name", "degree", "institution", "issuer"):
        if p.get(key):
            texts.append(str(p[key]))
    for key in ("bullets", "details", "technologies"):
        texts.extend(str(x) for x in p.get(key) or [])
    return texts


def verified_skill_universe(facts: Iterable[Fact]) -> set[str]:
    """Every skill the verified facts establish: skill facts, project technologies, and skills named in
    verified text (bullets, summaries, titles, details)."""
    universe: set[str] = set()
    for fact in facts:
        if fact.status != "verified":
            continue
        p = fact.payload or {}
        if fact.type == "skill" and p.get("name"):
            universe.add(canonical(str(p["name"])))
        if fact.type == "project":
            universe |= {canonical(str(t)) for t in p.get("technologies") or []}
        for text in _fact_texts(fact):
            universe |= skills_in_text(text)
    return universe


def keyword_counts(document: ResumeDocument, keywords: Iterable[str]) -> dict[str, int]:
    """How often each keyword appears in the rendered document (tags of ambiguous skills counted too)."""
    wanted = set(keywords)
    counts = Counter(m.skill.name for m in find_skills_in_text(claims_text(document)) if m.skill.name in wanted)
    for _, item in document.items():
        for tag in item.tags:
            skill = lookup_skill(tag)
            if skill is not None and skill.ambiguous and skill.name in wanted:
                counts[skill.name] += 1
    return {k: counts.get(k, 0) for k in wanted}


def _ratio(hits: int, total: int) -> float:
    return round(hits / total, 3) if total else 1.0


def keyword_coverage(
    keywords: JobKeywords, *, profile_skills: set[str], original: ResumeDocument, tailored: ResumeDocument
) -> dict[str, Any]:
    """The API ``KeywordCoverage`` shape. Coverage is 1.0 when the job names no keywords of that kind."""
    in_original = document_skills(original)
    in_tailored = document_skills(tailored)
    rows = [
        {
            "keyword": keyword,
            "importance": importance,
            "in_profile": keyword in profile_skills,
            "in_original": keyword in in_original,
            "in_tailored": keyword in in_tailored,
        }
        for keyword, importance in keywords.all()
    ]

    def coverage(importance: str, column: str) -> float:
        group = [r for r in rows if r["importance"] == importance]
        return _ratio(sum(1 for r in group if r[column]), len(group))

    names = [k for k, _ in keywords.all()]
    max_repeats = max(keyword_counts(tailored, names).values(), default=0)
    return {
        "keywords": rows,
        "required_coverage": {
            "original": coverage("required", "in_original"),
            "tailored": coverage("required", "in_tailored"),
        },
        "preferred_coverage": {
            "original": coverage("preferred", "in_original"),
            "tailored": coverage("preferred", "in_tailored"),
        },
        "gaps": [r["keyword"] for r in rows if not r["in_profile"]],
        "stuffing": {"max_repeats": max_repeats, "passed": max_repeats <= STUFFING_WARN},
    }
