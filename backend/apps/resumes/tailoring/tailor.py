"""Deterministic tailoring of the master document to one job.

Operations (each recorded as a Change with a reason that names the job keywords):

- ``skills_reordered``: skills inside a category, and categories, by relevance to the job.
- ``bullet_reordered``: bullets inside one item by relevance.
- ``item_reordered``: projects by relevance. Experience, internships, and education keep their
  chronological order; tailoring never reorders them.
- ``section_reordered``: for freshers only, Projects moves above Experience/Internships when the
  projects match more of the job's keywords.
- ``item_removed`` / ``bullet_removed``: only when the document does not fit the page limit, least
  relevant first (achievements, certifications, extra bullets, then whole projects). Experience and
  education entries, the first bullet of an experience entry, and contact details are never removed.

Nothing is ever added: every operation reorders or removes content of the master document.

Decision: ``reuse_original`` when the master already fits the page limit and every reordering is
immaterial. A reordering is immaterial when it would not raise the relevance of what a reader sees
first: the number of job keywords among the first three skills, the relevance of each item's first
bullet, and the relevance of the first project. Moving a section is always material.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from ..rendering.document import ResumeDocument, Section
from ..rendering.layout import Layout
from .keywords import JobKeywords, document_skills, skills_in_text
from .master import CHRONOLOGICAL_SECTIONS, canonical

CHANGE_TYPES = (
    "section_reordered",
    "item_reordered",
    "item_removed",
    "bullet_removed",
    "bullet_reordered",
    "bullet_rephrased",
    "skills_reordered",
    "summary_rephrased",
)
BULLET_SECTIONS = ("experience", "internships", "projects", "education")
MAX_REMOVALS = 200

LayoutFn = Callable[[ResumeDocument, int], Layout]
T = TypeVar("T")


@dataclass
class Change:
    type: str
    section: str | None
    target_id: str | None
    before: str | None
    after: str | None
    reason: str
    fact_ids: list[str] = field(default_factory=list)
    source: str = "deterministic"  # deterministic | llm
    data: dict[str, Any] = field(default_factory=dict)  # what replay needs (orders, new text)
    revertible: bool = True
    reverted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "section": self.section,
            "target_id": self.target_id,
            "before": self.before,
            "after": self.after,
            "reason": self.reason,
            "fact_ids": list(self.fact_ids),
            "source": self.source,
            "data": dict(self.data),
            "revertible": self.revertible,
            "reverted": self.reverted,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Change:
        return cls(
            type=str(data["type"]),
            section=data.get("section"),
            target_id=data.get("target_id"),
            before=data.get("before"),
            after=data.get("after"),
            reason=str(data.get("reason") or ""),
            fact_ids=[str(x) for x in data.get("fact_ids") or []],
            source=str(data.get("source") or "deterministic"),
            data=dict(data.get("data") or {}),
            revertible=bool(data.get("revertible", True)),
            reverted=bool(data.get("reverted", False)),
        )


@dataclass
class TailoringResult:
    document: ResumeDocument
    changes: list[Change]
    decision: str  # reuse_original | tailored
    decision_reason: str
    layout: Layout
    master_layout: Layout


# Replay -----------------------------------------------------------------------------------------


def _reorder(values: list[T], order: list[str], key: Callable[[T], str]) -> list[T]:
    """``values`` in ``order``; values the order does not mention keep their place after them."""
    by_key = {key(v): v for v in values}
    head = [by_key[k] for k in dict.fromkeys(order) if k in by_key]
    taken = {key(v) for v in head}
    return head + [v for v in values if key(v) not in taken]


def _apply(doc: ResumeDocument, change: Change) -> None:
    order = [str(x) for x in change.data.get("order") or []]
    if change.type == "section_reordered":
        doc.sections = _reorder(doc.sections, order, lambda s: s.key)
    elif change.type == "skills_reordered":
        skills = doc.section("skills")
        if skills is None:
            return
        if change.target_id == "skills":
            skills.items = _reorder(skills.items, order, lambda i: i.id)
        else:
            found = doc.find_item(change.target_id or "")
            if found:
                found[1].tags = _reorder(found[1].tags, order, lambda t: t)
    elif change.type == "bullet_reordered":
        found = doc.find_item(change.target_id or "")
        if found:
            found[1].bullets = _reorder(found[1].bullets, order, lambda b: b.id)
    elif change.type == "item_reordered":
        section = doc.section(change.section or "")
        if section is not None:
            section.items = _reorder(section.items, order, lambda i: i.id)
    elif change.type == "item_removed":
        for section in doc.sections:
            section.items = [i for i in section.items if i.id != change.target_id]
        doc.sections = [s for s in doc.sections if s.items]
    elif change.type == "bullet_removed":
        for _, item in doc.items():
            item.bullets = [b for b in item.bullets if b.id != change.target_id]
    elif change.type == "bullet_rephrased":
        hit = doc.find_bullet(change.target_id or "")
        text = str(change.data.get("text") or "")
        if hit and text:
            bullet = hit[2]
            bullet.original_text = bullet.original_text if bullet.original_text is not None else bullet.text
            bullet.text, bullet.source = text, "rephrased"
    elif change.type == "summary_rephrased":
        text = str(change.data.get("text") or "")
        if doc.summary is not None and text:
            doc.summary.text, doc.summary.source = text, "rephrased"


def apply_changes(master: ResumeDocument, changes: Iterable[Change]) -> ResumeDocument:
    """The master with every non-reverted change replayed in order. Robust to reverted earlier changes."""
    doc = master.copy()
    for change in changes:
        if not change.reverted:
            _apply(doc, change)
    return doc


# Relevance --------------------------------------------------------------------------------------


class Relevance:
    def __init__(self, keywords: JobKeywords) -> None:
        self.weights = keywords.weights()

    def skills(self, text: str) -> list[str]:
        """Job keywords mentioned in ``text``, most important first."""
        found = [s for s in skills_in_text(text) if s in self.weights]
        return sorted(found, key=lambda s: (-self.weights[s], s))

    def text(self, text: str) -> int:
        return sum(self.weights[s] for s in self.skills(text))

    def tag(self, tag: str) -> int:
        return self.weights.get(canonical(tag), 0)

    def item_keywords(self, item: Any) -> list[str]:
        text = " ".join([item.heading or "", item.subheading or "", *(b.text for b in item.bullets)])
        found = set(self.skills(text)) | {canonical(t) for t in item.tags if canonical(t) in self.weights}
        return sorted(found, key=lambda s: (-self.weights[s], s))

    def item(self, item: Any) -> int:
        return sum(self.weights[s] for s in self.item_keywords(item))


def _list(values: list[str], limit: int = 4) -> str:
    values = list(dict.fromkeys(values))[:limit]
    if len(values) <= 1:
        return "".join(values)
    return ", ".join(values[:-1]) + " and " + values[-1]


def _sorted_by(values: list[T], score: Callable[[T], int]) -> list[T]:
    return [v for _, v in sorted(enumerate(values), key=lambda pair: (-score(pair[1]), pair[0]))]


# Planning ---------------------------------------------------------------------------------------


def _reorder_changes(
    doc: ResumeDocument, rel: Relevance, skill_fact_ids: dict[str, str], *, is_fresher: bool
) -> tuple[list[Change], bool]:
    """Reordering changes and whether any of them is material (see module docstring)."""
    changes: list[Change] = []
    material = False

    skills = doc.section("skills")
    if skills is not None:
        before_top = [t for i in skills.items for t in i.tags][:3]
        new_tags: dict[str, list[str]] = {}
        for item in skills.items:
            ordered_tags = _sorted_by(item.tags, rel.tag)
            new_tags[item.id] = ordered_tags
            if ordered_tags != item.tags:
                moved = [t for t in ordered_tags if rel.tag(t) > 0]
                changes.append(
                    Change(
                        type="skills_reordered",
                        section="skills",
                        target_id=item.id,
                        before=", ".join(item.tags),
                        after=", ".join(ordered_tags),
                        reason=f"Listed {_list(moved)} first in {item.heading} because the job asks for "
                        f"{'them' if len(moved) > 1 else 'it'}.",
                        fact_ids=[skill_fact_ids[canonical(t)] for t in moved if canonical(t) in skill_fact_ids],
                        data={"order": ordered_tags},
                    )
                )
        new_items = _sorted_by(skills.items, lambda i: sum(rel.tag(t) for t in i.tags))
        if [i.id for i in new_items] != [i.id for i in skills.items]:
            lead_categories = [i for i in new_items if sum(rel.tag(t) for t in i.tags) > 0]
            keywords = [t for i in lead_categories for t in i.tags if rel.tag(t) > 0]
            changes.append(
                Change(
                    type="skills_reordered",
                    section="skills",
                    target_id="skills",
                    before=" > ".join(i.heading for i in skills.items),
                    after=" > ".join(i.heading for i in new_items),
                    reason=f"Moved {_list([i.heading for i in lead_categories], 3)} up because "
                    f"{'they hold' if len(lead_categories) > 1 else 'it holds'} the job's keywords "
                    f"({_list(keywords)}).",
                    fact_ids=[skill_fact_ids[canonical(t)] for t in keywords if canonical(t) in skill_fact_ids],
                    data={"order": [i.id for i in new_items]},
                )
            )
        after_top = [t for i in new_items for t in new_tags[i.id]][:3]
        if sum(1 for t in after_top if rel.tag(t)) > sum(1 for t in before_top if rel.tag(t)):
            material = True

    for section in doc.sections:
        if section.key not in BULLET_SECTIONS:
            continue
        for item in section.items:
            if len(item.bullets) < 2:
                continue
            ordered_bullets = _sorted_by(item.bullets, lambda b: rel.text(b.text))
            if [b.id for b in ordered_bullets] == [b.id for b in item.bullets]:
                continue
            lead = rel.skills(ordered_bullets[0].text)
            changes.append(
                Change(
                    type="bullet_reordered",
                    section=section.key,
                    target_id=item.id,
                    before="\n".join(b.text for b in item.bullets),
                    after="\n".join(b.text for b in ordered_bullets),
                    reason=f"Put the bullet about {_list(lead)} first in {item.heading or section.title} because "
                    "the job asks for it.",
                    fact_ids=[item.fact_id] if item.fact_id else [],
                    data={"order": [b.id for b in ordered_bullets]},
                )
            )
            if rel.text(ordered_bullets[0].text) > rel.text(item.bullets[0].text):
                material = True

    projects = doc.section("projects")
    if projects is not None and len(projects.items) > 1:
        ordered_items = _sorted_by(projects.items, rel.item)
        if [i.id for i in ordered_items] != [i.id for i in projects.items]:
            lead_items = [i for i in ordered_items if rel.item(i) > 0]
            keywords = [k for i in lead_items for k in rel.item_keywords(i)]
            changes.append(
                Change(
                    type="item_reordered",
                    section="projects",
                    target_id="projects",
                    before="\n".join(i.heading for i in projects.items),
                    after="\n".join(i.heading for i in ordered_items),
                    reason=f"Listed {_list([i.heading for i in lead_items], 3)} first because "
                    f"{'they use' if len(lead_items) > 1 else 'it uses'} {_list(keywords)}, which the job asks for.",
                    fact_ids=[i.fact_id for i in lead_items if i.fact_id],
                    data={"order": [i.id for i in ordered_items]},
                )
            )
            if rel.item(ordered_items[0]) > rel.item(projects.items[0]):
                material = True

    work = [s for s in doc.sections if s.key in ("experience", "internships")]
    if is_fresher and projects is not None and work:
        project_score = sum(rel.item(i) for i in projects.items)
        work_score = sum(rel.item(i) for s in work for i in s.items)
        if project_score > work_score:
            keys = [s.key for s in doc.sections]
            first_work = min(keys.index(s.key) for s in work)
            new_keys = [k for k in keys if k != "projects"]
            new_keys.insert(first_work, "projects")
            if new_keys != keys:
                keywords = [k for i in projects.items for k in rel.item_keywords(i)]
                titles = {s.key: s.title for s in doc.sections}
                changes.append(
                    Change(
                        type="section_reordered",
                        section="projects",
                        target_id="projects",
                        before=" > ".join(titles[k] for k in keys),
                        after=" > ".join(titles[k] for k in new_keys),
                        reason=f"Moved Projects above {_list([s.title for s in work], 2)}: for a fresher, your "
                        f"projects match more of the job's keywords ({_list(keywords)}).",
                        fact_ids=[i.fact_id for i in projects.items if i.fact_id],
                        data={"order": new_keys},
                    )
                )
                material = True
    return changes, material


@dataclass(frozen=True)
class _Candidate:
    score: int
    rank: int
    position: int
    section: Section
    item_id: str
    bullet_id: str | None
    label: str
    keywords: tuple[str, ...]
    fact_id: str | None


def _removal_candidates(doc: ResumeDocument, rel: Relevance) -> list[_Candidate]:
    out: list[_Candidate] = []
    position = 0
    for section in doc.sections:
        for item in section.items:
            position += 1
            if section.key in ("achievements", "certifications", "projects"):
                rank = {"achievements": 0, "certifications": 1, "projects": 4}[section.key]
                label = item.heading or (item.bullets[0].text if item.bullets else item.id)
                out.append(
                    _Candidate(
                        rel.item(item), rank, position, section, item.id, None, label,
                        tuple(rel.item_keywords(item)), item.fact_id,
                    )
                )  # fmt: skip
            if section.key in BULLET_SECTIONS:
                rank = 3 if section.key in ("experience", "internships") else 2
                for bullet in item.bullets[1:]:
                    position += 1
                    out.append(
                        _Candidate(
                            rel.text(bullet.text), rank, position, section, item.id, bullet.id, bullet.text,
                            tuple(rel.skills(bullet.text)), bullet.fact_id,
                        )
                    )  # fmt: skip
    # Least relevant first; among equals the lower rank, then the one further down the page.
    return sorted(out, key=lambda c: (c.score, c.rank, -c.position))


def _removal(candidate: _Candidate, page_limit: int) -> Change:
    pages = f"{page_limit}-page limit"
    why = (
        f"it mentions only {_list(list(candidate.keywords))} of the job's keywords"
        if candidate.keywords
        else "it mentions none of the job's keywords"
    )
    kind = {"achievements": "achievement", "certifications": "certification", "projects": "project"}.get(
        candidate.section.key, "entry"
    )
    if candidate.bullet_id is None:
        return Change(
            type="item_removed",
            section=candidate.section.key,
            target_id=candidate.item_id,
            before=candidate.label,
            after=None,
            reason=f"Removed this {kind} to fit the {pages}: {why}, the least of what remains.",
            fact_ids=[candidate.fact_id] if candidate.fact_id else [],
        )
    return Change(
        type="bullet_removed",
        section=candidate.section.key,
        target_id=candidate.bullet_id,
        before=candidate.label,
        after=None,
        reason=f"Removed this bullet to fit the {pages}: {why}, the least of what remains.",
        fact_ids=[candidate.fact_id] if candidate.fact_id else [],
    )


def _summary_of(changes: list[Change], present: list[str]) -> str:
    kinds = {c.type for c in changes}
    parts = []
    reordered = [
        label
        for label, types in (
            ("skills", {"skills_reordered"}),
            ("bullets", {"bullet_reordered"}),
            ("projects", {"item_reordered"}),
            ("sections", {"section_reordered"}),
        )
        if kinds & types
    ]
    if reordered:
        parts.append(f"Reordered {_list(reordered)} so the job's keywords you have ({_list(present)}) come first")
    removed = sum(1 for c in changes if c.type in ("item_removed", "bullet_removed"))
    if removed:
        parts.append(f"removed {removed} less relevant item(s) to fit the page limit")
    if not parts:
        return "Tailored for this job."
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."


def plan_tailoring(
    master: ResumeDocument,
    keywords: JobKeywords,
    page_limit: int,
    layout_fn: LayoutFn,
    *,
    skill_fact_ids: dict[str, str] | None = None,
    is_fresher: bool = False,
) -> TailoringResult:
    rel = Relevance(keywords)
    present = [k for k, _ in keywords.all() if k in document_skills(master)]  # job keywords the resume has
    master_layout = layout_fn(master, page_limit)
    reorders, material = _reorder_changes(master, rel, skill_fact_ids or {}, is_fresher=is_fresher)
    pages = f"{page_limit} page{'s' if page_limit != 1 else ''}"

    if master_layout.fits and not material:
        if not rel.weights:
            why = "the job names no skills CareerPilot recognizes, so there is nothing to reorder"
        elif not present:
            why = "none of the job's keywords are in your verified profile, so there is nothing to move forward"
        else:
            why = f"already leads with the job's keywords you have ({_list(present)})"
        return TailoringResult(
            document=master.copy(),
            changes=[],
            decision="reuse_original",
            decision_reason=f"Your master resume already fits {pages} and {why}. It is reused unchanged.",
            layout=master_layout,
            master_layout=master_layout,
        )

    changes = list(reorders)
    doc = apply_changes(master, changes)
    layout = layout_fn(doc, page_limit)
    removals = 0
    while not layout.fits and removals < MAX_REMOVALS:
        candidates = _removal_candidates(doc, rel)
        if not candidates:
            break
        change = _removal(candidates[0], page_limit)
        changes.append(change)
        _apply(doc, change)
        layout = layout_fn(doc, page_limit)
        removals += 1
    doc = apply_changes(master, changes)  # the stored result is always the replay of its changes
    reason = _summary_of(changes, present)
    if not layout.fits:
        reason += (
            f" It still does not fit {pages} at the minimum font size and margins; shorten or remove some "
            "facts in your profile, or raise the page limit."
        )
    elif master_layout.fits:
        reason = reason.rstrip(".") + "; the master resume already fit the page limit."
    return TailoringResult(
        document=doc,
        changes=changes,
        decision="tailored",
        decision_reason=reason,
        layout=layout,
        master_layout=master_layout,
    )


def is_chronological_section(key: str) -> bool:
    return key in CHRONOLOGICAL_SECTIONS
