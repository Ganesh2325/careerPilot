"""Data types produced by deterministic resume extraction.

Everything here is a candidate claim, not a verified fact. The profile review step
(the profile API) turns confirmed items into VerifiedProfessionalFact rows.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class SectionKind(StrEnum):
    HEADER = "header"
    SUMMARY = "summary"
    SKILLS = "skills"
    EXPERIENCE = "experience"
    INTERNSHIPS = "internships"
    PROJECTS = "projects"
    EDUCATION = "education"
    CERTIFICATIONS = "certifications"
    ACHIEVEMENTS = "achievements"
    OTHER = "other"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class SourceSpan:
    """Where a claim came from. Lines are 1-based and inclusive in the normalized text."""

    section: SectionKind
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    severity: Severity = Severity.WARNING


@dataclass(frozen=True)
class PartialDate:
    year: int
    month: int | None = None

    def ordinal(self, *, end: bool = False) -> int:
        """Month index for comparisons. Year-only dates count as January (start) or December (end)."""
        month = self.month if self.month is not None else (12 if end else 1)
        return self.year * 12 + (month - 1)

    def iso(self) -> str:
        return f"{self.year:04d}-{self.month:02d}" if self.month else f"{self.year:04d}"


@dataclass(frozen=True)
class DateRange:
    raw: str
    start: PartialDate | None
    end: PartialDate | None
    is_current: bool = False


@dataclass
class ExtractedField:
    value: str
    source: SourceSpan


@dataclass
class LinkItem:
    kind: str  # linkedin | github | portfolio | other
    url: str
    source: SourceSpan | None  # None when the link came from document hyperlink metadata


@dataclass
class ContactDetails:
    full_name: ExtractedField | None = None
    email: ExtractedField | None = None
    phone: ExtractedField | None = None
    links: list[LinkItem] = field(default_factory=list)


@dataclass
class SkillItem:
    name: str
    category: str
    raw: str
    recognized: bool
    evidence: list[str]  # skills_section | experience | internships | projects
    sources: list[SourceSpan]


@dataclass
class ExperienceItem:
    title: str | None
    organization: str | None
    location: str | None
    dates: DateRange | None
    is_internship: bool
    bullets: list[str]
    skills_mentioned: list[str]
    source: SourceSpan
    issues: list[Issue] = field(default_factory=list)


@dataclass
class ProjectItem:
    name: str
    technologies: list[str]
    bullets: list[str]
    url: str | None
    dates: DateRange | None
    source: SourceSpan
    issues: list[Issue] = field(default_factory=list)


@dataclass
class EducationItem:
    institution: str | None
    degree: str | None
    dates: DateRange | None
    grade: str | None
    details: list[str]
    source: SourceSpan
    issues: list[Issue] = field(default_factory=list)


@dataclass
class CertificationItem:
    name: str
    issuer: str | None
    date: PartialDate | None
    source: SourceSpan


@dataclass
class TextItem:
    text: str
    source: SourceSpan


@dataclass
class OtherSection:
    heading: str
    text: str
    source: SourceSpan


@dataclass
class DerivedValue:
    """A value computed from extracted data, not stated in the resume. Always user-editable."""

    value: str | None
    reason: str


@dataclass
class ExtractedProfile:
    contact: ContactDetails
    summary: TextItem | None
    skills: list[SkillItem]
    experience: list[ExperienceItem]
    projects: list[ProjectItem]
    education: list[EducationItem]
    certifications: list[CertificationItem]
    achievements: list[TextItem]
    other_sections: list[OtherSection]
    experience_level: DerivedValue
    warnings: list[Issue]
    extractor_version: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
