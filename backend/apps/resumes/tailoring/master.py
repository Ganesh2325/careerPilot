"""Build the master ResumeDocument from the user's verified facts.

Only facts with ``status == "verified"`` are used; anything else passed in is ignored (callers also
filter, this is the second line). Order: summary, skills grouped by category, experience (full-time,
newest first), internships (newest first), projects, education (newest first), certifications,
achievements. Items and bullets carry fact ids: an item's id is its fact id and a bullet's id is
``<fact_id>:b<index>`` where ``index`` is the bullet's position in the verified payload, so ids stay
stable when bullets are reordered or removed.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from common.skills import SkillCategory, lookup_skill

from ..rendering.document import SECTION_TITLES, Bullet, Contact, Item, Link, ResumeDocument, Section, Summary

VERIFIED = "verified"
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
CATEGORY_ORDER = (
    SkillCategory.PROGRAMMING_LANGUAGE.value,
    SkillCategory.FRAMEWORK.value,
    SkillCategory.DATABASE.value,
    SkillCategory.CLOUD_DEVOPS.value,
    SkillCategory.AI_ML.value,
    SkillCategory.TOOL.value,
    SkillCategory.CONCEPT.value,
    SkillCategory.UNCATEGORIZED.value,
)
CATEGORY_LABELS = {
    SkillCategory.PROGRAMMING_LANGUAGE.value: "Languages",
    SkillCategory.FRAMEWORK.value: "Frameworks & Libraries",
    SkillCategory.DATABASE.value: "Databases",
    SkillCategory.CLOUD_DEVOPS.value: "Cloud & DevOps",
    SkillCategory.AI_ML.value: "AI & ML",
    SkillCategory.TOOL.value: "Tools",
    SkillCategory.CONCEPT.value: "Concepts",
    SkillCategory.UNCATEGORIZED.value: "Other",
}
SECTION_ORDER = ("skills", "experience", "internships", "projects", "education", "certifications", "achievements")
# Sections whose items keep their chronological order and are never removed by tailoring.
CHRONOLOGICAL_SECTIONS = ("experience", "internships", "education")


@dataclass(frozen=True)
class Fact:
    """A fact row reduced to what the builder needs (no Django)."""

    id: str
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    status: str = VERIFIED
    sort_order: int = 0


def verified_only(facts: Iterable[Fact]) -> list[Fact]:
    return [f for f in facts if f.status == VERIFIED]


# Dates ------------------------------------------------------------------------------------------


def format_date(value: str | None) -> str | None:
    """``2024-03`` -> ``Mar 2024``; ``2024`` -> ``2024``. Anything else is returned unchanged."""
    if not value:
        return None
    if len(value) >= 7 and value[4] == "-" and value[:4].isdigit() and value[5:7].isdigit():
        month = int(value[5:7])
        if 1 <= month <= 12:
            return f"{MONTHS[month - 1]} {value[:4]}"
    return value


def format_range(start: str | None, end: str | None, is_current: bool = False) -> str | None:
    first = format_date(start)
    last = "Present" if is_current else format_date(end)
    if first and last:
        return first if first == last else f"{first} – {last}"
    return first or last


def _month_index(value: str | None) -> int | None:
    if not value or not value[:4].isdigit():
        return None
    month = int(value[5:7]) if len(value) >= 7 and value[5:7].isdigit() else 12
    return int(value[:4]) * 12 + month - 1


def chronology_key(payload: dict[str, Any]) -> tuple[int, int, int]:
    """Larger is newer: (has a date, end or current, start). Undated entries sort last."""
    end = 10**7 if payload.get("is_current") else _month_index(payload.get("end") or payload.get("date"))
    start = _month_index(payload.get("start"))
    if end is None and start is None:
        return (0, 0, 0)
    return (1, end if end is not None else start or 0, start if start is not None else end or 0)


# Items ------------------------------------------------------------------------------------------


def _text(value: Any) -> str:
    return " ".join(str(value).split()) if value else ""


def _bullets(fact_id: str, values: Any) -> list[Bullet]:
    return [
        Bullet(id=f"{fact_id}:b{n}", text=_text(text), fact_id=fact_id)
        for n, text in enumerate(values or [])
        if _text(text)
    ]


def skill_category(payload: dict[str, Any]) -> str:
    category = str(payload.get("category") or "")
    if category in CATEGORY_LABELS and category != SkillCategory.UNCATEGORIZED.value:
        return category
    known = lookup_skill(str(payload.get("name") or ""))
    return known.category.value if known else SkillCategory.UNCATEGORIZED.value


def expected_item(fact: Fact) -> Item | None:
    """The item the master builder writes for one fact (also used by the consistency gates)."""
    p = fact.payload or {}
    if fact.type == "experience":
        title, org, location = _text(p.get("title")), _text(p.get("organization")), _text(p.get("location"))
        heading = title or org
        sub_parts = [org, location] if title else [location]
        return Item(
            id=fact.id,
            fact_id=fact.id,
            heading=heading,
            subheading=", ".join(x for x in sub_parts if x) or None,
            meta=format_range(p.get("start"), p.get("end"), bool(p.get("is_current"))),
            bullets=_bullets(fact.id, p.get("bullets")),
        )
    if fact.type == "project":
        technologies = [_text(t) for t in p.get("technologies") or [] if _text(t)]
        return Item(
            id=fact.id,
            fact_id=fact.id,
            heading=_text(p.get("name")) or "Project",
            subheading=", ".join(technologies) or None,
            meta=format_range(p.get("start"), p.get("end")),
            url=_text(p.get("url")) or None,
            bullets=_bullets(fact.id, p.get("bullets")),
            tags=technologies,
        )
    if fact.type == "education":
        degree, institution, grade = _text(p.get("degree")), _text(p.get("institution")), _text(p.get("grade"))
        sub_parts = [institution if degree else "", f"Grade: {grade}" if grade else ""]
        return Item(
            id=fact.id,
            fact_id=fact.id,
            heading=degree or institution,
            subheading=" | ".join(x for x in sub_parts if x) or None,
            meta=format_range(p.get("start"), p.get("end")),
            bullets=_bullets(fact.id, p.get("details")),
        )
    if fact.type == "certification":
        return Item(
            id=fact.id,
            fact_id=fact.id,
            heading=_text(p.get("name")),
            subheading=_text(p.get("issuer")) or None,
            meta=format_date(p.get("date")),
        )
    if fact.type == "achievement":
        return Item(id=fact.id, fact_id=fact.id, heading="", bullets=_bullets(fact.id, [p.get("text")]))
    return None


def fact_bullet_text(fact: Fact, bullet_id: str) -> str | None:
    """The verified text behind a bullet id, or None when the id does not belong to this fact."""
    prefix = f"{fact.id}:b"
    if not bullet_id.startswith(prefix) or not bullet_id[len(prefix) :].isdigit():
        return None
    index = int(bullet_id[len(prefix) :])
    p = fact.payload or {}
    values = (
        p.get("details")
        if fact.type == "education"
        else [p.get("text")]
        if fact.type == "achievement"
        else p.get("bullets")
    )
    values = list(values or [])
    return _text(values[index]) if index < len(values) else None


# Builder ----------------------------------------------------------------------------------------


@dataclass
class Master:
    document: ResumeDocument
    skill_fact_ids: dict[str, str]  # canonical skill name -> fact id
    facts: dict[str, Fact]


def canonical(name: str) -> str:
    skill = lookup_skill(name)
    return skill.name if skill else " ".join(name.split())


def _first(facts: list[Fact], fact_type: str) -> Fact | None:
    return next((f for f in facts if f.type == fact_type), None)


def build_contact(facts: list[Fact], location: str | None) -> Contact:
    name, email, phone = (_first(facts, t) for t in ("contact_name", "contact_email", "contact_phone"))
    links = []
    seen: set[str] = set()
    for f in facts:
        url = _text((f.payload or {}).get("url"))
        if f.type == "link" and url and url not in seen:
            seen.add(url)
            links.append(Link(kind=str((f.payload or {}).get("kind") or "other"), url=url))
    return Contact(
        name=_text(name.payload.get("value")) or None if name else None,
        email=_text(email.payload.get("value")) or None if email else None,
        phone=_text(phone.payload.get("value")) or None if phone else None,
        location=_text(location) or None,
        links=links,
    )


def build_master(facts: Iterable[Fact], *, location: str | None = None, page_size: str = "A4") -> Master:
    usable = sorted(verified_only(facts), key=lambda f: (f.sort_order, f.id))
    sections: dict[str, list[Item]] = {key: [] for key in SECTION_ORDER}

    summary_fact = _first(usable, "summary")
    summary = (
        Summary(text=_text(summary_fact.payload.get("text")), fact_ids=[summary_fact.id])
        if summary_fact and _text(summary_fact.payload.get("text"))
        else None
    )

    skill_ids: dict[str, str] = {}
    by_category: dict[str, list[str]] = {}
    for f in usable:
        if f.type != "skill":
            continue
        name = _text(f.payload.get("name"))
        key = canonical(name) if name else ""
        if not key or key in skill_ids:
            continue
        skill_ids[key] = f.id
        by_category.setdefault(skill_category(f.payload), []).append(name)
    for category in CATEGORY_ORDER:
        if by_category.get(category):
            sections["skills"].append(
                Item(
                    id=f"skills:{category}", fact_id=None, heading=CATEGORY_LABELS[category], tags=by_category[category]
                )
            )

    def ordered(fact_type: str, keep: Any = None, *, chronological: bool = True) -> list[Fact]:
        chosen = [f for f in usable if f.type == fact_type and (keep is None or keep(f))]
        if chronological:
            chosen.sort(key=lambda f: chronology_key(f.payload or {}), reverse=True)  # stable: ties keep fact order
        return chosen

    def add(section: str, chosen: list[Fact]) -> None:
        for f in chosen:
            item = expected_item(f)
            if item is not None and (item.bullets or item.heading):
                sections[section].append(item)

    add("experience", ordered("experience", lambda f: not f.payload.get("is_internship")))
    add("internships", ordered("experience", lambda f: bool(f.payload.get("is_internship"))))
    add("projects", ordered("project"))
    add("education", ordered("education"))
    add("certifications", ordered("certification"))
    add("achievements", ordered("achievement", chronological=False))

    document = ResumeDocument(
        page_size=page_size,
        contact=build_contact(usable, location),
        summary=summary,
        sections=[Section(key, SECTION_TITLES[key], items) for key, items in sections.items() if items],
    )
    return Master(document=document, skill_fact_ids=skill_ids, facts={f.id: f for f in usable})
