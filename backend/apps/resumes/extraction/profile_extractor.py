"""Assemble a structured, source-referenced profile from normalized resume text."""

from __future__ import annotations

from datetime import date

from .contact import extract_contact
from .dates import duration_months
from .entries import (
    collect_skills,
    parse_certifications,
    parse_education,
    parse_experience,
    parse_projects,
    parse_text_items,
)
from .sections import Section, split_sections
from .types import (
    DerivedValue,
    ExperienceItem,
    ExtractedProfile,
    Issue,
    OtherSection,
    SectionKind,
    Severity,
    SourceSpan,
    TextItem,
)

EXTRACTOR_VERSION = "deterministic-1"


def extract_profile(text: str, *, document_links: tuple[str, ...] = (), today: date | None = None) -> ExtractedProfile:
    today = today or date.today()
    sections = split_sections(text)
    by_kind: dict[SectionKind, list[Section]] = {}
    for section in sections:
        by_kind.setdefault(section.kind, []).append(section)

    def of(kind: SectionKind) -> list[Section]:
        return by_kind.get(kind, [])

    experience: list[ExperienceItem] = []
    for section in of(SectionKind.EXPERIENCE) + of(SectionKind.INTERNSHIPS):
        experience.extend(parse_experience(section, today=today))
    projects = [p for s in of(SectionKind.PROJECTS) for p in parse_projects(s, today=today)]
    education = [e for s in of(SectionKind.EDUCATION) for e in parse_education(s, today=today)]
    certifications = [c for s in of(SectionKind.CERTIFICATIONS) for c in parse_certifications(s)]
    achievements = [a for s in of(SectionKind.ACHIEVEMENTS) for a in parse_text_items(s)]
    skills = collect_skills(of(SectionKind.SKILLS), experience, projects)

    summary = None
    summary_sections = [s for s in of(SectionKind.SUMMARY) if s.lines]
    if summary_sections:
        first = summary_sections[0]
        summary = TextItem(
            " ".join(line for _, line in first.lines),
            SourceSpan(SectionKind.SUMMARY, first.start_line, first.end_line),
        )

    other_sections = [
        OtherSection(s.heading, "\n".join(line for _, line in s.lines), SourceSpan(s.kind, s.start_line, s.end_line))
        for s in of(SectionKind.OTHER)
        if s.lines
    ]

    warnings: list[Issue] = []
    if len(sections) == 1:
        warnings.append(
            Issue("no_sections_found", "No standard resume headings were found, so little could be extracted.")
        )
    for kind, label in ((SectionKind.EDUCATION, "education"), (SectionKind.SKILLS, "skills")):
        if not of(kind):
            warnings.append(Issue(f"missing_{label}_section", f"No {label} section was found.", Severity.INFO))

    return ExtractedProfile(
        contact=extract_contact(sections, document_links),
        summary=summary,
        skills=skills,
        experience=experience,
        projects=projects,
        education=education,
        certifications=certifications,
        achievements=achievements,
        other_sections=other_sections,
        experience_level=derive_experience_level(experience, today=today),
        warnings=warnings,
        extractor_version=EXTRACTOR_VERSION,
    )


def derive_experience_level(experience: list[ExperienceItem], *, today: date) -> DerivedValue:
    """Classify from dated full-time roles only. Internships do not count as full-time experience."""
    full_time = [item for item in experience if not item.is_internship]
    if not full_time:
        reason = "No full-time roles found"
        if any(item.is_internship for item in experience):
            reason += "; internships are listed but do not count toward years of experience"
        return DerivedValue("fresher", reason + ".")

    intervals: list[tuple[int, int]] = []
    undated = 0
    for item in full_time:
        months = duration_months(item.dates, today=today) if item.dates else None
        if months is None or item.dates is None or item.dates.start is None:
            undated += 1
            continue
        start = item.dates.start.ordinal()
        intervals.append((start, start + months - 1))
    if undated:
        return DerivedValue(None, f"{undated} full-time role(s) have missing or incomplete dates; please set this.")

    total = _merged_length(intervals)
    if total < 12:
        level = "fresher"
    elif total < 36:
        level = "early_career"
    elif total < 84:
        level = "mid_level"
    else:
        level = "senior"
    years, months = divmod(total, 12)
    return DerivedValue(level, f"About {years} year(s) {months} month(s) of full-time experience, overlaps merged.")


def _merged_length(intervals: list[tuple[int, int]]) -> int:
    total = 0
    current: tuple[int, int] | None = None
    for start, end in sorted(intervals):
        if current is None or start > current[1] + 1:
            if current is not None:
                total += current[1] - current[0] + 1
            current = (start, end)
        else:
            current = (current[0], max(current[1], end))
    if current is not None:
        total += current[1] - current[0] + 1
    return total
