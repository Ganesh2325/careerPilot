"""Quality gates for a resume document (docs/AGENT_ARCHITECTURE.md section 7).

Each gate returns ``{"key", "label", "passed", "severity", "findings"}``. ``block`` gates that fail stop
acceptance; ``warn`` gates inform; ``info`` marks a passing informational gate. The report's
``passed`` is true when no ``block`` gate failed. Gates re-read the user's current verified facts and
never trust what the tailoring step recorded about itself.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from ..extraction.file_validation import FileKind
from ..extraction.text_extraction import ExtractionError, extract_text
from ..rendering.document import ResumeDocument
from ..rendering.layout import MIN_FONT_PT, MIN_MARGIN_IN, Layout
from ..rendering.metrics import to_winansi
from ..rendering.pdf import render_pdf
from .keywords import (
    STUFFING_BLOCK,
    STUFFING_WARN,
    JobKeywords,
    document_skills,
    keyword_counts,
    verified_skill_universe,
)
from .master import CHRONOLOGICAL_SECTIONS, Fact, canonical, chronology_key, expected_item, fact_bullet_text
from .rephrase import RewriteContext, context_for, validate_rewrite

GATES: tuple[tuple[str, str, str], ...] = (
    ("factual_accuracy", "Factual accuracy", "block"),
    ("skills_authenticity", "Skills authenticity", "block"),
    ("experience_consistency", "Experience consistency", "block"),
    ("date_consistency", "Date consistency", "block"),
    ("keyword_relevance", "Keyword relevance", "warn"),
    ("grammar", "Grammar", "warn"),
    ("ats_readability", "ATS readability", "block"),
    ("page_count", "Page count", "block"),
    ("professional_formatting", "Professional formatting", "warn"),
)
LABELS = {key: label for key, label, _ in GATES}
SECTION_FACT_TYPES = {
    "experience": "experience",
    "internships": "experience",
    "projects": "project",
    "education": "education",
    "certifications": "certification",
    "achievements": "achievement",
}
ATS_MIN_BULLET_RATIO = 0.9


@dataclass
class GateInput:
    document: ResumeDocument
    master: ResumeDocument
    facts: dict[str, Fact]  # the user's current verified facts by id
    keywords: JobKeywords
    coverage: dict[str, Any]
    layout: Layout
    page_limit: int
    location: str | None = None
    rephrase_findings: list[str] = field(default_factory=list)


@dataclass
class _Gate:
    key: str
    severity: str
    findings: list[str] = field(default_factory=list)
    passed: bool = True

    def fail(self, finding: str) -> None:
        self.passed = False
        self.findings.append(finding)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": LABELS[self.key],
            "passed": self.passed,
            "severity": self.severity,
            "findings": [f[:500] for f in self.findings[:30]],
        }


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# Individual gates -------------------------------------------------------------------------------


def factual_accuracy(inp: GateInput) -> _Gate:
    gate = _Gate("factual_accuracy", "block")
    facts, doc = inp.facts, inp.document
    universe = verified_skill_universe(facts.values())

    def values(fact_type: str, key: str) -> set[str]:
        return {_norm(str(f.payload.get(key) or "")) for f in facts.values() if f.type == fact_type}

    contact = doc.contact
    for label, value, allowed in (
        ("name", contact.name, values("contact_name", "value")),
        ("email", contact.email, values("contact_email", "value")),
        ("phone", contact.phone, values("contact_phone", "value")),
    ):
        if value and _norm(value) not in allowed:
            gate.fail(f"The {label} in the header is not a verified contact detail.")
    links = {_norm(str(f.payload.get("url") or "")) for f in facts.values() if f.type == "link"}
    for link in contact.links:
        if _norm(link.url) not in links:
            gate.fail("A link in the header is not a verified link.")
    if contact.location and _norm(contact.location) != _norm(inp.location or ""):
        gate.fail("The location in the header is not the location in your profile.")

    if doc.summary is not None:
        fact = next((facts.get(i) for i in doc.summary.fact_ids if facts.get(i)), None)
        if fact is None or fact.type != "summary":
            gate.fail("The summary is not linked to a verified summary.")
        else:
            original = _norm(str(fact.payload.get("text") or ""))
            text = _norm(doc.summary.text)
            if text != original and (
                doc.summary.source != "rephrased"
                or validate_rewrite(original, text, RewriteContext(verified_skills=frozenset(universe)))
            ):
                gate.fail("The summary differs from your verified summary.")

    checked_bullets = 0
    for section, item in doc.items():
        if section.key == "skills":
            continue
        fact = facts.get(item.fact_id or "")
        expected_type = SECTION_FACT_TYPES.get(section.key)
        if fact is None:
            gate.fail(f"'{item.heading or item.id}' is not linked to one of your verified facts.")
            continue
        if fact.type != expected_type:
            gate.fail(f"'{item.heading or item.id}' is in the wrong section for its fact.")
        for bullet in item.bullets:
            checked_bullets += 1
            if bullet.fact_id != fact.id:
                gate.fail(f"A bullet under '{item.heading or section.title}' is linked to a different fact.")
                continue
            expected = fact_bullet_text(fact, bullet.id)
            if expected is None:
                gate.fail(f"A bullet under '{item.heading or section.title}' does not exist in the verified fact.")
                continue
            if _norm(bullet.text) == _norm(expected):
                continue
            accepted = (
                bullet.source == "rephrased"
                and _norm(bullet.original_text or "") == _norm(expected)
                and not validate_rewrite(expected, bullet.text, context_for(item, universe))
            )
            if not accepted:
                gate.fail(f"A bullet under '{item.heading or section.title}' differs from the verified text.")
    if gate.passed:
        gate.findings.insert(0, f"Every item and {_plural(checked_bullets, 'bullet')} trace back to verified facts.")
    gate.findings.extend(inp.rephrase_findings)
    return gate


def skills_authenticity(inp: GateInput) -> _Gate:
    gate = _Gate("skills_authenticity", "block")
    universe = verified_skill_universe(inp.facts.values())
    skill_facts = {canonical(str(f.payload.get("name") or "")) for f in inp.facts.values() if f.type == "skill"}
    mentioned = document_skills(inp.document)
    for skill in sorted(mentioned - universe):
        gate.fail(f"{skill} appears in the resume but is not in your verified facts.")
    skills = inp.document.section("skills")
    for item in skills.items if skills else []:
        for tag in item.tags:
            if canonical(tag) not in skill_facts:
                gate.fail(f"{tag} is listed under {item.heading} but is not a verified skill.")
    if gate.passed:
        gate.findings.append(f"All {_plural(len(mentioned), 'skill')} in the resume are in your verified profile.")
    return gate


def experience_consistency(inp: GateInput) -> _Gate:
    gate = _Gate("experience_consistency", "block")
    present = {item.fact_id for _, item in inp.document.items() if item.fact_id}
    for fact in inp.facts.values():
        if fact.type in ("experience", "education") and fact.id not in present:
            label = fact.payload.get("title") or fact.payload.get("degree") or fact.payload.get("organization")
            gate.fail(f"'{label or 'An entry'}' from your verified {fact.type} is missing.")
    for section, item in inp.document.items():
        item_fact = inp.facts.get(item.fact_id or "")
        if item_fact is None or section.key == "skills":
            continue
        fact = item_fact
        expected = expected_item(fact)
        if expected is None:
            continue
        if fact.type == "experience":
            wanted = "internships" if fact.payload.get("is_internship") else "experience"
            if section.key != wanted:
                gate.fail(f"'{item.heading}' is listed under {section.title} instead of {wanted.title()}.")
        for field_name, label in (("heading", "title"), ("subheading", "details"), ("url", "link")):
            if (getattr(item, field_name) or "") != (getattr(expected, field_name) or ""):
                gate.fail(f"The {label} of '{expected.heading or item.id}' differs from the verified value.")
        if fact.type == "project" and [canonical(t) for t in item.tags] != [canonical(t) for t in expected.tags]:
            gate.fail(f"The technologies of '{expected.heading}' differ from the verified project.")
    if gate.passed:
        gate.findings.append("Titles, organizations, degrees, and links match your verified facts.")
    return gate


def date_consistency(inp: GateInput) -> _Gate:
    gate = _Gate("date_consistency", "block")
    for _, item in inp.document.items():
        fact = inp.facts.get(item.fact_id or "")
        expected = expected_item(fact) if fact else None
        if expected is not None and (item.meta or "") != (expected.meta or ""):
            gate.fail(f"The dates of '{item.heading or item.id}' differ from the verified dates.")
    for section in inp.document.sections:
        if section.key not in CHRONOLOGICAL_SECTIONS:
            continue
        keys = [chronology_key(inp.facts[i.fact_id].payload) for i in section.items if i.fact_id in inp.facts]
        if any(a < b for a, b in pairwise(keys)):
            gate.fail(f"{section.title} is not in reverse-chronological order.")
    if gate.passed:
        gate.findings.append("Dates match your verified facts and entries are newest first.")
    return gate


def keyword_relevance(inp: GateInput) -> _Gate:
    gate = _Gate("keyword_relevance", "info")
    cov = inp.coverage
    rows = cov.get("keywords") or []
    required = [r for r in rows if r["importance"] == "required"]
    if required:
        hit = sum(1 for r in required if r["in_tailored"])
        gate.findings.append(
            f"Covers {hit} of {len(required)} required keywords ({round(cov['required_coverage']['tailored'] * 100)}%)."
        )
    else:
        gate.findings.append("The job names no required skills that CareerPilot recognizes.")
    if cov.get("gaps"):
        gate.findings.append("Not in your verified profile, so left out (gaps): " + ", ".join(cov["gaps"][:10]) + ".")
    names = [r["keyword"] for r in rows]
    counts = keyword_counts(inp.document, names)
    original = keyword_counts(inp.master, names)
    for keyword, count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        if count > STUFFING_BLOCK and count > original.get(keyword, 0):
            gate.severity = "block"
            gate.fail(f"{keyword} appears {count} times, more than {STUFFING_BLOCK} (keyword stuffing).")
        elif count > STUFFING_WARN:
            if gate.severity == "info":
                gate.severity = "warn"
            gate.fail(f"{keyword} appears {count} times; more than {STUFFING_WARN} reads as repetitive.")
    return gate


_DOUBLED = re.compile(r"\b(\w+)\s+\1\b", re.IGNORECASE)
_PAIRS = (("(", ")"), ("[", "]"), ("{", "}"))


def grammar(inp: GateInput) -> _Gate:
    gate = _Gate("grammar", "warn")
    texts: list[tuple[str, str, bool]] = []
    if inp.document.summary:
        texts.append(("the summary", inp.document.summary.text, False))
    for _, item, bullet in inp.document.bullets():
        texts.append((f"a bullet under '{item.heading or 'Achievements'}'", bullet.text, True))
    for where, text, is_bullet in texts:
        doubled = _DOUBLED.search(text)
        if doubled and not doubled.group(1).isdigit():
            gate.fail(f"Repeated word '{doubled.group(1)}' in {where}.")
        if "  " in text:
            gate.fail(f"Double space in {where}.")
        if is_bullet and text[:1].islower():
            gate.fail(f"{where[0].upper() + where[1:]} starts with a lowercase letter.")
        if any(text.count(a) != text.count(b) for a, b in _PAIRS):
            gate.fail(f"Unbalanced brackets in {where}.")
    if gate.passed:
        gate.findings.append("No repeated words, double spaces, lowercase bullet starts, or unbalanced brackets.")
    return gate


def _pdf_text(layout: Layout, title: str) -> tuple[str, int | None]:
    data = render_pdf(layout, title=title)
    extracted = extract_text(data, FileKind.PDF)
    return extracted.text, extracted.page_count


def ats_readability(inp: GateInput, pdf_text: Callable[[Layout, str], tuple[str, int | None]] = _pdf_text) -> _Gate:
    gate = _Gate("ats_readability", "block")
    doc = inp.document
    try:
        raw, pages = pdf_text(inp.layout, doc.contact.name or "Resume")
    except ExtractionError as exc:
        gate.fail(f"The rendered PDF could not be read back ({exc.code}).")
        return gate
    extracted = _norm(raw)

    def readable(text: str) -> bool:
        return _norm(to_winansi(text).text) in extracted

    if doc.contact.name and not readable(doc.contact.name):
        gate.fail("Your name cannot be read from the PDF text layer.")
    titles = ["SUMMARY"] if doc.summary else []
    titles += [s.title.upper() for s in doc.sections if s.items]
    for title in titles:
        if not readable(title):
            gate.fail(f"The section heading {title} cannot be read from the PDF.")
    bullets = [b.text for _, _, b in doc.bullets()]
    ok = sum(1 for text in bullets if readable(text))
    if bullets and ok / len(bullets) < ATS_MIN_BULLET_RATIO:
        gate.fail(f"Only {ok} of {len(bullets)} bullets can be read from the PDF text layer.")
    if inp.layout.unsupported_chars:
        shown = " ".join(repr(c) for c in inp.layout.unsupported_chars[:8])
        gate.fail(f"Characters the PDF font cannot show were replaced with '?': {shown}.")
    if pages is not None and pages != inp.layout.page_count:
        gate.fail("The PDF page count does not match the layout.")
    if gate.passed:
        gate.findings.append(
            f"Single column, standard headings, selectable text: the name, {_plural(len(titles), 'heading')}, "
            f"and {ok} of {_plural(len(bullets), 'bullet')} read back from the PDF."
        )
    return gate


def page_count(inp: GateInput) -> _Gate:
    gate = _Gate("page_count", "block")
    layout = inp.layout
    if layout.font_size_pt < MIN_FONT_PT or layout.margin_in < MIN_MARGIN_IN:
        gate.fail("The layout uses a font or margin below the minimum.")
    pages = _plural(layout.page_count, "page")
    if layout.page_count > inp.page_limit:
        gate.fail(
            f"Needs {pages} at {layout.font_size_pt:g} pt and {layout.margin_in:g} in margins; "
            f"the limit is {inp.page_limit}."
        )
    else:
        gate.findings.append(
            f"Fits {pages} (limit {inp.page_limit}) at {layout.font_size_pt:g} pt body text and "
            f"{layout.margin_in:g} in margins."
        )
    return gate


_MONTH_YEAR = re.compile(r"^[A-Z][a-z]{2} \d{4}$")
_YEAR = re.compile(r"^\d{4}$")


def professional_formatting(inp: GateInput) -> _Gate:
    gate = _Gate("professional_formatting", "warn")
    doc = inp.document
    if not doc.contact.email:
        gate.fail("No verified email address in the header.")
    if not doc.contact.name:
        gate.fail("No verified name in the header.")
    styles: set[str] = set()
    for _, item in doc.items():
        for part in re.split(r"\s+–\s+", item.meta or ""):
            if _MONTH_YEAR.match(part):
                styles.add("month and year")
            elif _YEAR.match(part):
                styles.add("year only")
    if len(styles) > 1:
        gate.fail("Dates mix month-and-year and year-only formats; add months to your verified dates for consistency.")
    endings = [b.text.rstrip()[-1:] == "." for _, _, b in doc.bullets() if b.text.strip()]
    if endings and 0 < sum(endings) < len(endings):
        gate.fail("Some bullets end with a period and some do not.")
    if gate.passed:
        gate.findings.append("Header has your email; dates and bullet punctuation are consistent.")
    return gate


def run_gates(inp: GateInput) -> dict[str, Any]:
    results = [
        factual_accuracy(inp),
        skills_authenticity(inp),
        experience_consistency(inp),
        date_consistency(inp),
        keyword_relevance(inp),
        grammar(inp),
        ats_readability(inp),
        page_count(inp),
        professional_formatting(inp),
    ]
    passed = not any(g.severity == "block" and not g.passed for g in results)
    return {"passed": passed, "gates": [g.to_dict() for g in results]}
