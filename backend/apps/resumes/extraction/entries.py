"""Section-level parsers that turn lines into structured, source-referenced items.

Heuristics fill a field only when the text supports it. When a value cannot be
identified it stays None and an issue is recorded, so the review screen can ask the user.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from common.skills import SkillCategory, find_skills_in_text, lookup_skill, unique_skill_names

from .contact import URL_RE, clean_url
from .dates import SINGLE_DATE_RE, find_date_range, parse_date, validate_range
from .sections import Section
from .text_extraction import BULLET
from .types import (
    CertificationItem,
    DateRange,
    EducationItem,
    ExperienceItem,
    Issue,
    ProjectItem,
    SectionKind,
    Severity,
    SkillItem,
    SourceSpan,
    TextItem,
)

_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|intern|internship|analyst|manager|lead|architect|consultant|scientist|designer|"
    r"associate|specialist|administrator|trainee|sde|programmer|researcher|assistant|officer|head|director|"
    r"founder|co-founder|member|volunteer|fellow|tester|technician|executive|coordinator|apprentice)\b",
    re.IGNORECASE,
)
_INTERN_RE = re.compile(r"\bintern(ship)?\b", re.IGNORECASE)
_WORK_MODE_RE = re.compile(r"^(remote|hybrid|on-?site|in-?office|wfh)$", re.IGNORECASE)
_STRONG_SEP = re.compile(r"\s*(?:\||•|·|\t|\s–\s|\s—\s|\s-\s)\s*")
_TECH_LABEL = re.compile(
    r"^(?:tech(?:nologies)?(?: used)?|tech stack|stack|tools(?: used)?|built with|skills used)\s*[:\-–]\s*(.+)$",
    re.IGNORECASE,
)
_SKILL_SPLIT = re.compile(r"\s*(?:,|\||•|·|;|\band\b|\(|\))\s*")
_SKILL_LABEL = re.compile(r"^([A-Za-z][A-Za-z /&+-]{1,40}?)\s*[:–—]\s*(.+)$")
# Long degree names match in any case; abbreviations only in their usual capitalization,
# so ordinary words such as "be" or "me" are not mistaken for degrees.
_DEGREE_WORDS_RE = re.compile(
    r"\b(bachelor(?:'s)?|master(?:'s)?|diploma|doctorate|associate degree|higher secondary|senior secondary|"
    r"secondary school|class\s+(?:x|xii|10|12)(?:th)?|(?:10|12)th|a-levels?|high school)(?!\w)",
    re.IGNORECASE,
)
_DEGREE_ABBR_RE = re.compile(
    r"(?<![\w.])(B\.?\s?Tech|M\.?\s?Tech|B\.E\.?|BE|M\.E\.?|B\.?\s?Sc|M\.?\s?Sc|BCA|MCA|MBA|BBA|B\.?\s?Com|"
    r"M\.?\s?Com|Ph\.?\s?D|HSC|SSC|CBSE|ICSE|Intermediate)(?![\w])\.?"
)


def _degree_match(text: str) -> re.Match[str] | None:
    return _DEGREE_ABBR_RE.search(text) or _DEGREE_WORDS_RE.search(text)


_INSTITUTION_RE = re.compile(
    r"\b(university|institute|college|school|academy|vidyalaya|polytechnic|iit|nit|iiit|bits|"
    r"vit|srm|iisc|iim|campus)\b",
    re.IGNORECASE,
)
_GRADE_RE = re.compile(
    r"\b(?:c?gpa|cpi|sgpa|grade|percentage|score)\s*[:\-]?\s*\d{1,3}(?:\.\d{1,2})?(?:\s*/\s*\d{1,3}(?:\.\d{1,2})?)?\s*%?"
    r"|\b\d{2,3}(?:\.\d{1,2})?\s*%",
    re.IGNORECASE,
)
_KNOWN_ISSUERS = (
    "Amazon Web Services", "AWS", "Google Cloud", "Google", "Microsoft", "Oracle", "IBM", "Meta", "Cisco",
    "Coursera", "Udemy", "edX", "NPTEL", "HackerRank", "LinkedIn Learning", "freeCodeCamp", "Infosys",
    "DeepLearning.AI", "Databricks", "Salesforce", "MongoDB", "Red Hat", "Linux Foundation", "CNCF",
)  # fmt: skip


def _span(section: Section, start: int, end: int) -> SourceSpan:
    return SourceSpan(section.kind, start, end)


def _is_bullet(line: str) -> bool:
    return line.startswith(BULLET)


def _strip_bullet(line: str) -> str:
    return line[len(BULLET) :].strip() if _is_bullet(line) else line.strip()


# --------------------------------------------------------------------------- skills


@dataclass
class _SkillAccumulator:
    items: dict[str, SkillItem] = field(default_factory=dict)

    def add(self, raw: str, evidence: str, source: SourceSpan, *, allow_unrecognized: bool) -> None:
        raw = raw.strip().strip(".").strip()
        if not raw or len(raw) > 40 or not re.search(r"[A-Za-z]", raw):
            return
        skill = lookup_skill(raw)
        if skill is None and not allow_unrecognized:
            return
        name = skill.name if skill else raw
        category = skill.category.value if skill else SkillCategory.UNCATEGORIZED.value
        key = name.lower()
        item = self.items.get(key)
        if item is None:
            self.items[key] = SkillItem(name, category, raw, skill is not None, [evidence], [source])
            return
        if evidence not in item.evidence:
            item.evidence.append(evidence)
        if source not in item.sources:
            item.sources.append(source)


def parse_skill_list(text: str) -> list[str]:
    """Split "Languages: Java, Python (Django, Flask) | SQL" into individual items."""
    label = _SKILL_LABEL.match(text)
    if label and lookup_skill(label.group(1)) is None:
        text = label.group(2)
    return [part for part in _SKILL_SPLIT.split(_strip_bullet(text)) if part and part.strip()]


# --------------------------------------------------------------------------- entry grouping


@dataclass
class _RawEntry:
    header: list[tuple[int, str]] = field(default_factory=list)
    body: list[tuple[int, str]] = field(default_factory=list)

    @property
    def first_line(self) -> int:
        return (self.header or self.body)[0][0]

    @property
    def last_line(self) -> int:
        return (self.body or self.header)[-1][0]


def _looks_like_entry_header(line: str, next_line: str | None, previous_text: str) -> bool:
    if find_date_range(line) is not None:
        return True
    words = line.split()
    if len(words) > 12 or line[0].islower():
        return False
    # "Sample Retail Co." followed by "Software Engineer   07/2017 - 02/2021".
    if next_line is not None and not _is_bullet(next_line) and find_date_range(next_line) is not None:
        return True
    if line.endswith((".", ",", ";")):
        return False
    # A short line between a finished bullet and a new bullet list starts a new entry.
    if next_line is not None and _is_bullet(next_line) and previous_text.endswith((".", "!", "?", ")")):
        return True
    return bool(_STRONG_SEP.search(line) or _TITLE_WORDS.search(line) or URL_RE.search(line))


def group_entries(lines: list[tuple[int, str]]) -> list[_RawEntry]:
    """Group section lines into entries: header lines followed by bullet lines."""
    entries: list[_RawEntry] = []
    current: _RawEntry | None = None
    for index, (number, line) in enumerate(lines):
        next_line = lines[index + 1][1] if index + 1 < len(lines) else None
        if _is_bullet(line):
            if current is None:
                current = _RawEntry()
                entries.append(current)
            current.body.append((number, _strip_bullet(line)))
            continue
        starts_new = (
            current is None
            or (current.body and _looks_like_entry_header(line, next_line, current.body[-1][1]))
            or (
                not current.body
                and any(find_date_range(h) for _, h in current.header)
                and find_date_range(line) is not None
            )
        )
        if starts_new:
            current = _RawEntry(header=[(number, line)])
            entries.append(current)
        elif current is not None and current.body:
            # Wrapped continuation of the previous bullet (common in PDF text).
            last_number, last_text = current.body[-1]
            current.body[-1] = (last_number, f"{last_text} {line.strip()}")
        elif current is not None:
            current.header.append((number, line))
    return entries


def _header_text_without_dates(entry: _RawEntry) -> tuple[DateRange | None, list[str]]:
    dates = None
    parts: list[str] = []
    for _, line in entry.header:
        found = find_date_range(line) if dates is None else None
        if found is not None:
            dates, (start, end) = found
            line = (line[:start] + " | " + line[end:]).strip()
        line = re.sub(r"\(\s*\|\s*\)", "", line)
        parts.extend(p.strip(" ()") for p in _STRONG_SEP.split(line) if p.strip(" ()|"))
    return dates, parts


# --------------------------------------------------------------------------- experience


def parse_experience(section: Section, *, today: date) -> list[ExperienceItem]:
    items: list[ExperienceItem] = []
    for entry in group_entries(section.lines):
        dates, parts = _header_text_without_dates(entry)
        title, organization, location = _assign_title_org_location(parts)
        bullets = [text for _, text in entry.body]
        header_text = " ".join(line for _, line in entry.header)
        is_internship = section.kind is SectionKind.INTERNSHIPS or bool(_INTERN_RE.search(header_text))
        issues: list[Issue] = []
        if title is None:
            issues.append(Issue("missing_title", "Job title could not be identified."))
        if organization is None:
            issues.append(Issue("missing_organization", "Employer could not be identified."))
        if dates is None:
            issues.append(Issue("missing_dates", "Employment dates were not found."))
        else:
            if dates.start is None:
                issues.append(Issue("missing_start_date", f"Start date missing in '{dates.raw}'."))
            issues.extend(validate_range(dates, today=today, allow_future_end=False))
        mentions = find_skills_in_text(" ".join([header_text, *bullets]))
        items.append(
            ExperienceItem(
                title=title,
                organization=organization,
                location=location,
                dates=dates,
                is_internship=is_internship,
                bullets=bullets,
                skills_mentioned=unique_skill_names(mentions),
                source=_span(section, entry.first_line, entry.last_line),
                issues=issues,
            )
        )
    return items


def _assign_title_org_location(parts: list[str]) -> tuple[str | None, str | None, str | None]:
    if len(parts) == 1:
        single = parts[0]
        for splitter in (r"\s+at\s+", r"\s*@\s*", r",\s*"):
            pieces = [p.strip() for p in re.split(splitter, single, maxsplit=1)]
            if len(pieces) == 2 and all(pieces) and any(_TITLE_WORDS.search(p) for p in pieces):
                parts = pieces
                break
    title = next((p for p in parts if _TITLE_WORDS.search(p)), None)
    rest = [p for p in parts if p is not title]
    location = None
    for part in reversed(rest):
        if _WORK_MODE_RE.match(part) or re.fullmatch(r"[A-Za-z .]+,\s*[A-Za-z .]+", part):
            location = part
            break
    if location is None and len(rest) >= 2 and len(rest[-1].split()) <= 3 and not re.search(r"\d", rest[-1]):
        # "Title | Company | City": the trailing short part is the location.
        location = rest[-1]
    rest = [p for p in rest if p is not location]
    organization = rest[0] if rest else None
    return title, organization, location


# --------------------------------------------------------------------------- projects


def parse_projects(section: Section, *, today: date) -> list[ProjectItem]:
    items: list[ProjectItem] = []
    for entry in group_entries(section.lines):
        dates, parts = _header_text_without_dates(entry)
        technologies: list[str] = []
        url = None
        name_parts: list[str] = []
        for part in parts:
            if url is None and (m := URL_RE.search(part)):
                url = clean_url(m.group(1))
                remainder = URL_RE.sub("", part).strip(" :-")
                if remainder and remainder.lower() not in {"github", "link", "demo", "live"}:
                    name_parts.append(remainder)
                continue
            tech = _TECH_LABEL.match(part)
            paren = re.fullmatch(r"(.*?)\s*\(([^()]+)\)?", part)
            if tech:
                technologies.extend(parse_skill_list(tech.group(1)))
            elif paren and paren.group(1) and _is_mostly_skills(paren.group(2)):
                # "Expense Splitter (React, Node.js, MongoDB)"
                name_parts.append(paren.group(1))
                technologies.extend(parse_skill_list(paren.group(2)))
            elif name_parts and _is_mostly_skills(part):
                technologies.extend(parse_skill_list(part))
            else:
                name_parts.append(part)
        bullets: list[str] = []
        for _, text in entry.body:
            tech = _TECH_LABEL.match(text)
            if tech:
                technologies.extend(parse_skill_list(tech.group(1)))
            else:
                bullets.append(text)
        mentioned = unique_skill_names(find_skills_in_text(" ".join(bullets)))
        normalized_tech = _dedupe([_canonical_or_raw(t) for t in technologies])
        issues: list[Issue] = []
        if dates is not None:
            issues.extend(validate_range(dates, today=today, allow_future_end=False))
        name = name_parts[0] if name_parts else None
        if name is None:
            issues.append(Issue("missing_name", "Project name could not be identified."))
        items.append(
            ProjectItem(
                name=name or "Untitled project",
                technologies=_dedupe(normalized_tech + mentioned),
                bullets=bullets,
                url=url,
                dates=dates,
                source=_span(section, entry.first_line, entry.last_line),
                issues=issues,
            )
        )
    return items


def _canonical_or_raw(raw: str) -> str:
    skill = lookup_skill(raw)
    return skill.name if skill else raw.strip()


def _is_mostly_skills(text: str) -> bool:
    items = parse_skill_list(text)
    return len(items) >= 2 and sum(1 for i in items if lookup_skill(i)) / len(items) >= 0.5


def _dedupe(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for value in values:
        if value and value.lower() not in seen:
            seen[value.lower()] = value
    return list(seen.values())


# --------------------------------------------------------------------------- education


def _education_parts(text: str) -> list[str]:
    parts: list[str] = []
    for part in (p.strip(" (),") for p in _STRONG_SEP.split(text) if p.strip(" ()|,")):
        # "B.Tech in CSE, XYZ Institute of Technology" holds both values in one part.
        if _INSTITUTION_RE.search(part) and _degree_match(part) is not None:
            pieces = [x.strip(" ,") for x in re.split(r",\s*|\s+from\s+|\s+at\s+", part, maxsplit=1)]
            parts.extend(x for x in pieces if x)
        else:
            parts.append(part)
    return parts


def parse_education(section: Section, *, today: date) -> list[EducationItem]:
    groups: list[list[tuple[int, str]]] = []
    current: list[tuple[int, str]] = []
    has_institution = has_degree = False
    for number, line in section.lines:
        text = _strip_bullet(line)
        line_institution = bool(_INSTITUTION_RE.search(text))
        line_degree = _degree_match(text) is not None
        if current and ((line_institution and has_institution) or (line_degree and has_degree)):
            groups.append(current)
            current, has_institution, has_degree = [], False, False
        current.append((number, text))
        has_institution |= line_institution
        has_degree |= line_degree
    if current:
        groups.append(current)

    items: list[EducationItem] = []
    for group in groups:
        institution = degree = grade = None
        dates = None
        details: list[str] = []
        for _, text in group:
            remaining = text
            if dates is None and (found := find_date_range(remaining)):
                dates, (start, end) = found
                remaining = (remaining[:start] + remaining[end:]).strip(" |,-–")
            if grade is None and (g := _GRADE_RE.search(remaining)):
                grade = g.group(0).strip()
                remaining = (remaining[: g.start()] + remaining[g.end() :]).strip(" |,-–")
            for part in _education_parts(remaining):
                if institution is None and _INSTITUTION_RE.search(part) and _degree_match(part) is None:
                    institution = part
                elif degree is None and _degree_match(part) is not None:
                    degree = part
                else:
                    details.append(part)
        issues: list[Issue] = []
        if institution is None:
            issues.append(Issue("missing_institution", "Institution could not be identified."))
        if degree is None:
            issues.append(Issue("missing_degree", "Degree or qualification could not be identified."))
        if dates is None:
            issues.append(Issue("missing_dates", "Education dates were not found.", Severity.INFO))
        else:
            issues.extend(validate_range(dates, today=today, allow_future_end=True))
        items.append(
            EducationItem(
                institution=institution,
                degree=degree,
                dates=dates,
                grade=grade,
                details=details,
                source=_span(section, group[0][0], group[-1][0]),
                issues=issues,
            )
        )
    return items


# --------------------------------------------------------------------------- certifications, achievements


def parse_certifications(section: Section) -> list[CertificationItem]:
    items: list[CertificationItem] = []
    for number, line in section.lines:
        text = _strip_bullet(line)
        when = None
        if m := SINGLE_DATE_RE.search(text):
            when = parse_date(m.group(1))
            text = re.sub(r"\(\s*\)", "", text[: m.start()] + text[m.end() :]).strip(" ()|,-–")
        if not text:
            continue
        name, issuer = _split_certification(text)
        items.append(CertificationItem(name=name, issuer=issuer, date=when, source=_span(section, number, number)))
    return items


def _is_known_issuer(text: str) -> bool:
    return any(text.lower().startswith(issuer.lower()) for issuer in _KNOWN_ISSUERS)


def _split_certification(text: str) -> tuple[str, str | None]:
    """ "Name – Issuer", "Name | Issuer", or "Name, more name, Issuer"."""
    strong = [p.strip(" ,()") for p in re.split(r"\s*(?:\||–|—|\s-\s)\s*", text) if p.strip(" ,()")]
    if len(strong) >= 2:
        return strong[0], strong[1]
    parts = [p.strip() for p in text.split(",") if p.strip()]
    for index in range(len(parts) - 1, 0, -1):
        if _is_known_issuer(parts[index]):
            return ", ".join(parts[:index]), parts[index]
    mentioned = next((i for i in _KNOWN_ISSUERS if re.search(rf"\b{re.escape(i)}\b", text)), None)
    return text, mentioned


def parse_text_items(section: Section) -> list[TextItem]:
    items: list[TextItem] = []
    for number, line in section.lines:
        if _is_bullet(line) or not items:
            items.append(TextItem(_strip_bullet(line), _span(section, number, number)))
        else:
            previous = items[-1]
            items[-1] = TextItem(f"{previous.text} {line.strip()}", _span(section, previous.source.start_line, number))
    return items


def collect_skills(
    skill_sections: list[Section],
    experience: list[ExperienceItem],
    projects: list[ProjectItem],
) -> list[SkillItem]:
    acc = _SkillAccumulator()
    for section in skill_sections:
        for number, line in section.lines:
            for raw in parse_skill_list(line):
                acc.add(raw, "skills_section", _span(section, number, number), allow_unrecognized=True)
    for item in experience:
        evidence = "internships" if item.is_internship else "experience"
        for name in item.skills_mentioned:
            acc.add(name, evidence, item.source, allow_unrecognized=False)
    for project in projects:
        for name in project.technologies:
            acc.add(name, "projects", project.source, allow_unrecognized=False)
    return list(acc.items.values())
