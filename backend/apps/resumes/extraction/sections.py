"""Split normalized resume text into sections by recognizable headings."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .types import SectionKind

_HEADINGS: dict[SectionKind, tuple[str, ...]] = {
    SectionKind.SUMMARY: (
        "summary", "professional summary", "profile", "profile summary", "about me", "about",
        "objective", "career objective", "professional profile", "career summary",
    ),
    SectionKind.SKILLS: (
        "skills", "technical skills", "key skills", "core skills", "core competencies", "skills and tools",
        "technologies", "tech stack", "skill set", "skillset", "technical proficiency", "technical expertise",
        "tools and technologies", "skills summary", "technical summary",
    ),
    SectionKind.EXPERIENCE: (
        "experience", "work experience", "professional experience", "employment history", "work history",
        "employment", "career history", "relevant experience", "industry experience",
    ),
    SectionKind.INTERNSHIPS: ("internships", "internship", "internship experience", "internship experiences"),
    SectionKind.PROJECTS: (
        "projects", "personal projects", "academic projects", "key projects", "project experience",
        "selected projects", "major projects", "side projects", "project work",
    ),
    SectionKind.EDUCATION: (
        "education", "academic background", "academics", "educational qualifications", "academic qualifications",
        "education and training", "academic details", "educational background",
    ),
    SectionKind.CERTIFICATIONS: (
        "certifications", "certification", "certificates", "licenses and certifications",
        "licences and certifications", "courses and certifications", "certifications and courses",
        "certifications and training", "courses",
    ),
    SectionKind.ACHIEVEMENTS: (
        "achievements", "awards", "honors", "honours", "awards and achievements", "achievements and awards",
        "accomplishments", "honors and awards", "awards and honors", "key achievements",
    ),
    SectionKind.OTHER: (
        "languages", "spoken languages", "interests", "hobbies", "hobbies and interests", "publications",
        "volunteering", "volunteer experience", "extracurricular activities", "extra curricular activities",
        "extracurriculars", "positions of responsibility", "leadership", "references", "declaration",
        "personal details", "activities", "coursework", "relevant coursework",
    ),
}  # fmt: skip

_HEADING_INDEX = {alias: kind for kind, aliases in _HEADINGS.items() for alias in aliases}


@dataclass
class Section:
    kind: SectionKind
    heading: str
    heading_line: int | None  # 1-based; None for the header block
    lines: list[tuple[int, str]]  # (1-based line number, text), blank lines omitted

    @property
    def start_line(self) -> int:
        if self.lines:
            return self.lines[0][0]
        return self.heading_line or 1

    @property
    def end_line(self) -> int:
        if self.lines:
            return self.lines[-1][0]
        return self.heading_line or 1


def heading_kind(line: str) -> SectionKind | None:
    """Return the section a line introduces, or None when it is not a heading."""
    if len(line) > 45 or line.startswith("• "):
        return None
    key = re.sub(r"^[^\w]+|[^\w)]+$", "", line).strip()
    key = key.replace("&", " and ").replace("/", " and ")
    key = re.sub(r"\s+", " ", key).lower()
    if len(key.split()) > 5:
        return None
    return _HEADING_INDEX.get(key)


_INLINE_HEADING_KINDS = (SectionKind.SKILLS, SectionKind.SUMMARY)
_ENTRY_SECTIONS = (SectionKind.EXPERIENCE, SectionKind.INTERNSHIPS, SectionKind.PROJECTS)
_ENTRY_LABELS = {"technologies", "tech stack", "tools and technologies", "tools & technologies"}
_INLINE_HEADING = re.compile(r"^([A-Za-z][A-Za-z &/]{2,40}?)\s*[:–—]\s*(\S.*)$")


def _inline_heading(line: str, current: SectionKind) -> tuple[SectionKind, str, str] | None:
    """Detect "Technical Skills: Java, Python" style lines that open a section with content."""
    match = _INLINE_HEADING.match(line)
    if not match:
        return None
    label = match.group(1).strip()
    kind = heading_kind(label)
    if kind not in _INLINE_HEADING_KINDS or kind is current:
        return None
    # Inside entries, "Technologies: React, Django" describes that entry; it is not a new section.
    if current in _ENTRY_SECTIONS or label.lower() in _ENTRY_LABELS:
        return None
    return kind, match.group(1).strip(), match.group(2).strip()


def split_sections(text: str) -> list[Section]:
    sections = [Section(SectionKind.HEADER, "", None, [])]
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        kind = heading_kind(line)
        if kind is not None:
            sections.append(Section(kind, line.strip(), number, []))
            continue
        inline = _inline_heading(line, sections[-1].kind)
        if inline is not None:
            inline_kind, heading, remainder = inline
            sections.append(Section(inline_kind, heading, number, [(number, remainder)]))
            continue
        sections[-1].lines.append((number, line))
    return sections
