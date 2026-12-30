"""The ResumeDocument contract (docs/api-reference.md, Resumes: tailoring).

A document is a plain tree of dataclasses. Every item and bullet that states something about the
candidate carries the id of the verified fact it came from, so gates can trace each line back.
``to_dict``/``from_dict`` give the exact JSON shape of the API.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

PAGE_SIZES = ("A4", "LETTER")
SECTION_KEYS = ("skills", "experience", "internships", "projects", "education", "certifications", "achievements")
SECTION_TITLES = {
    "summary": "Summary",
    "skills": "Skills",
    "experience": "Experience",
    "internships": "Internships",
    "projects": "Projects",
    "education": "Education",
    "certifications": "Certifications",
    "achievements": "Achievements",
}


def _str_or_none(value: Any) -> str | None:
    return None if value is None else str(value)


@dataclass
class Link:
    kind: str
    url: str

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "url": self.url}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Link:
        return cls(kind=str(data.get("kind") or "other"), url=str(data.get("url") or ""))


@dataclass
class Contact:
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    links: list[Link] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "email": self.email,
            "phone": self.phone,
            "location": self.location,
            "links": [link.to_dict() for link in self.links],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Contact:
        return cls(
            name=_str_or_none(data.get("name")),
            email=_str_or_none(data.get("email")),
            phone=_str_or_none(data.get("phone")),
            location=_str_or_none(data.get("location")),
            links=[Link.from_dict(x) for x in data.get("links") or []],
        )


@dataclass
class Summary:
    text: str
    fact_ids: list[str] = field(default_factory=list)
    source: str = "original"  # original | rephrased

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "fact_ids": list(self.fact_ids), "source": self.source}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Summary:
        return cls(
            text=str(data.get("text") or ""),
            fact_ids=[str(x) for x in data.get("fact_ids") or []],
            source=str(data.get("source") or "original"),
        )


@dataclass
class Bullet:
    id: str
    text: str
    fact_id: str
    source: str = "original"  # original | rephrased
    original_text: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "fact_id": self.fact_id,
            "source": self.source,
            "original_text": self.original_text,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bullet:
        return cls(
            id=str(data["id"]),
            text=str(data.get("text") or ""),
            fact_id=str(data.get("fact_id") or ""),
            source=str(data.get("source") or "original"),
            original_text=_str_or_none(data.get("original_text")),
        )


@dataclass
class Item:
    id: str
    fact_id: str | None
    heading: str
    subheading: str | None = None
    meta: str | None = None
    url: str | None = None
    bullets: list[Bullet] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "fact_id": self.fact_id,
            "heading": self.heading,
            "subheading": self.subheading,
            "meta": self.meta,
            "url": self.url,
            "bullets": [b.to_dict() for b in self.bullets],
            "tags": list(self.tags),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Item:
        return cls(
            id=str(data["id"]),
            fact_id=_str_or_none(data.get("fact_id")),
            heading=str(data.get("heading") or ""),
            subheading=_str_or_none(data.get("subheading")),
            meta=_str_or_none(data.get("meta")),
            url=_str_or_none(data.get("url")),
            bullets=[Bullet.from_dict(b) for b in data.get("bullets") or []],
            tags=[str(t) for t in data.get("tags") or []],
        )


@dataclass
class Section:
    key: str
    title: str
    items: list[Item] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "title": self.title, "items": [i.to_dict() for i in self.items]}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Section:
        key = str(data["key"])
        return cls(
            key=key,
            title=str(data.get("title") or SECTION_TITLES.get(key, key.title())),
            items=[Item.from_dict(i) for i in data.get("items") or []],
        )


@dataclass
class ResumeDocument:
    page_size: str = "A4"
    contact: Contact = field(default_factory=Contact)
    summary: Summary | None = None
    sections: list[Section] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_size": self.page_size,
            "contact": self.contact.to_dict(),
            "summary": self.summary.to_dict() if self.summary else None,
            "sections": [s.to_dict() for s in self.sections],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResumeDocument:
        page_size = str(data.get("page_size") or "A4").upper()
        return cls(
            page_size=page_size if page_size in PAGE_SIZES else "A4",
            contact=Contact.from_dict(data.get("contact") or {}),
            summary=Summary.from_dict(data["summary"]) if data.get("summary") else None,
            sections=[Section.from_dict(s) for s in data.get("sections") or []],
        )

    def copy(self) -> ResumeDocument:
        return copy.deepcopy(self)

    def section(self, key: str) -> Section | None:
        return next((s for s in self.sections if s.key == key), None)

    def items(self) -> list[tuple[Section, Item]]:
        return [(s, i) for s in self.sections for i in s.items]

    def bullets(self) -> list[tuple[Section, Item, Bullet]]:
        return [(s, i, b) for s in self.sections for i in s.items for b in i.bullets]

    def find_item(self, item_id: str) -> tuple[Section, Item] | None:
        return next(((s, i) for s, i in self.items() if i.id == item_id), None)

    def find_bullet(self, bullet_id: str) -> tuple[Section, Item, Bullet] | None:
        return next(((s, i, b) for s, i, b in self.bullets() if b.id == bullet_id), None)

    def fact_ids(self) -> set[str]:
        """Every fact id the document relies on (items, bullets, summary)."""
        ids: set[str] = set(self.summary.fact_ids) if self.summary else set()
        for _, _, bullet in self.bullets():
            ids.add(bullet.fact_id)
        for _, item in self.items():
            if item.fact_id:
                ids.add(item.fact_id)
        return ids
