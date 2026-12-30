"""Contact detail extraction. Values are taken verbatim from the text; nothing is guessed."""

from __future__ import annotations

import re

from .sections import Section
from .types import ContactDetails, ExtractedField, LinkItem, SectionKind, SourceSpan

EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])")
PHONE_RE = re.compile(r"(?<![\w+])(\+?\d[\d\s().-]{8,18}\d)(?!\w)")
URL_RE = re.compile(
    r"(?<![\w@])((?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com)/[^\s|,;()<>]+"
    r"|https?://[^\s|,;()<>]+"
    r"|www\.[^\s|,;()<>]+)",
    re.IGNORECASE,
)
_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){1,3}$")
_NOT_NAME_WORDS = {"resume", "curriculum", "vitae", "cv", "profile", "developer", "engineer", "contact"}


def classify_link(url: str) -> str:
    lowered = url.lower()
    if "linkedin.com/" in lowered:
        return "linkedin"
    if "github.com/" in lowered or "gitlab.com/" in lowered:
        return "github"
    return "portfolio"


def clean_url(url: str) -> str:
    url = url.rstrip(".,;:)")
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    return url


def _span(section: Section, number: int) -> SourceSpan:
    return SourceSpan(section.kind, number, number)


def extract_contact(sections: list[Section], document_links: tuple[str, ...]) -> ContactDetails:
    contact = ContactDetails()
    header = sections[0]
    # Search the header first, then the rest, so the candidate's own details win over references.
    ordered = (
        [header]
        + [s for s in sections[1:] if s.kind is not SectionKind.OTHER]
        + [s for s in sections[1:] if s.kind is SectionKind.OTHER]
    )
    seen_urls: set[str] = set()

    for section in ordered:
        for number, line in section.lines:
            if contact.email is None and (m := EMAIL_RE.search(line)):
                contact.email = ExtractedField(m.group(0), _span(section, number))
            if contact.phone is None and section.kind in (SectionKind.HEADER, SectionKind.OTHER):
                for m in PHONE_RE.finditer(line):
                    digits = re.sub(r"\D", "", m.group(1))
                    if 10 <= len(digits) <= 15:
                        contact.phone = ExtractedField(m.group(1).strip(), _span(section, number))
                        break
            if section.kind is SectionKind.HEADER:
                for m in URL_RE.finditer(line):
                    url = clean_url(m.group(1))
                    if url.lower() not in seen_urls and "@" not in m.group(1):
                        seen_urls.add(url.lower())
                        contact.links.append(LinkItem(classify_link(url), url, _span(section, number)))

    for link in document_links:
        if link.lower().startswith("mailto:"):
            continue
        url = clean_url(link)
        if url.lower() not in seen_urls and classify_link(url) in ("linkedin", "github"):
            seen_urls.add(url.lower())
            contact.links.append(LinkItem(classify_link(url), url, None))

    contact.full_name = _find_name(header)
    return contact


def _find_name(header: Section) -> ExtractedField | None:
    for number, line in header.lines[:4]:
        candidate = line.split("|")[0].strip()
        if EMAIL_RE.search(candidate) or URL_RE.search(candidate) or PHONE_RE.search(candidate):
            continue
        if len(candidate) > 50 or not _NAME_RE.match(candidate):
            continue
        if {w.lower().strip(".") for w in candidate.split()} & _NOT_NAME_WORDS:
            continue
        return ExtractedField(candidate, SourceSpan(SectionKind.HEADER, number, number))
    return None
