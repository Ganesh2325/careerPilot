"""Plain-text rendering of a ResumeDocument (keyword checks, quality gates, stored extracted text)."""

from __future__ import annotations

from .document import SECTION_TITLES, ResumeDocument


def contact_line(document: ResumeDocument) -> str:
    c = document.contact
    parts = [x for x in (c.email, c.phone, c.location) if x] + [link.url for link in c.links]
    return " | ".join(parts)


def render_text(document: ResumeDocument) -> str:
    lines: list[str] = []
    if document.contact.name:
        lines.append(document.contact.name)
    contact = contact_line(document)
    if contact:
        lines.append(contact)
    if document.summary and document.summary.text.strip():
        lines += ["", SECTION_TITLES["summary"].upper(), document.summary.text]
    for section in document.sections:
        if not section.items:
            continue
        lines += ["", section.title.upper()]
        for item in section.items:
            if section.key == "skills":
                if item.tags:
                    lines.append(f"{item.heading}: {', '.join(item.tags)}")
                continue
            head = " | ".join(x for x in (item.heading, item.meta) if x)
            if head:
                lines.append(head)
            sub = " | ".join(x for x in (item.subheading, item.url) if x)
            if sub:
                lines.append(sub)
            lines.extend(f"• {bullet.text}" for bullet in item.bullets)
    return "\n".join(lines).strip()
