"""Deterministic single-column layout of a ResumeDocument into pages of draw operations.

Page sizes: A4 595 x 842 pt, Letter 612 x 792 pt. Styles: name bold 18 pt; contact line at body size;
section headings bold 11.5 pt, uppercase, with a rule under them; item heading bold with the dates
right-aligned; subheading regular; bullets with a hanging indent; skills as "Category: a, b, c".

Lines are wrapped with the Helvetica metrics in ``metrics.py``. Page breaks never leave a section
heading or an item heading at the bottom of a page without the line that follows it, and never split
one bullet across pages. The same document and settings always give the same layout.

Minimums are enforced here, not only in callers: body text is never below 10 pt and margins never
below 0.5 in (``layout_document`` raises ``ValueError``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .document import SECTION_TITLES, Item, ResumeDocument
from .metrics import Font, text_width, to_winansi

PAGE_SIZES_PT: dict[str, tuple[float, float]] = {"A4": (595.0, 842.0), "LETTER": (612.0, 792.0)}
MIN_FONT_PT = 10.0
MIN_MARGIN_IN = 0.5
MAX_FONT_PT = 10.5
MAX_MARGIN_IN = 0.7
# Tried in order by ``fit``: margins shrink before the font does.
FIT_STEPS: tuple[tuple[float, float], ...] = ((10.5, 0.7), (10.5, 0.6), (10.5, 0.5), (10.25, 0.5), (10.0, 0.5))
NAME_PT = 18.0
HEADING_PT = 11.5
BULLET = "•"
BULLET_INDENT = 4.0
TEXT_INDENT = 14.0
CONTACT_SEPARATOR = "  |  "


@dataclass(frozen=True)
class DrawOp:
    """``text`` at baseline (x, y); ``rule`` from (x, y) to (x2, y2); ``link`` rectangle (x, y)-(x2, y2)."""

    kind: str
    x: float
    y: float
    text: str = ""
    font: Font = "regular"
    size: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    url: str = ""


@dataclass
class Layout:
    pages: list[list[DrawOp]]
    page_count: int
    font_size_pt: float
    margin_in: float
    overflow_lines: int
    page_width: float
    page_height: float
    page_limit: int | None = None
    unsupported_chars: tuple[str, ...] = ()

    @property
    def fits(self) -> bool:
        return self.page_limit is None or self.page_count <= self.page_limit

    def summary(self) -> dict[str, Any]:
        """The API ``Layout`` shape."""
        return {
            "page_count": self.page_count,
            "page_limit": self.page_limit if self.page_limit is not None else self.page_count,
            "font_size_pt": self.font_size_pt,
            "margin_in": self.margin_in,
            "fits": self.fits,
        }

    def texts(self) -> list[str]:
        return [op.text for page in self.pages for op in page if op.kind == "text"]


# Text runs and wrapping ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Span:
    text: str
    font: Font = "regular"
    size: float = 10.5
    url: str | None = None


@dataclass
class _Piece:
    text: str
    font: Font
    size: float
    url: str | None

    @property
    def width(self) -> float:
        return text_width(self.text, self.font, self.size)


@dataclass
class _Word:
    pieces: list[_Piece]
    space_before: bool

    @property
    def width(self) -> float:
        return sum(p.width for p in self.pieces)


@dataclass
class _Placed:
    x: float
    text: str
    font: Font
    size: float
    url: str | None


_TOKEN = re.compile(r"\s+|\S+")


class _Collector:
    """Maps every string to WinAnsi once and remembers characters that could not be drawn."""

    def __init__(self) -> None:
        self.unsupported: dict[str, None] = {}

    def clean(self, text: str) -> str:
        mapped = to_winansi(text)
        for ch in mapped.unsupported:
            self.unsupported.setdefault(ch, None)
        return mapped.text


def _words(spans: list[Span]) -> list[_Word]:
    words: list[_Word] = []
    pending_space = False
    for span in spans:
        for token in _TOKEN.findall(span.text):
            if token.isspace():
                pending_space = True
                continue
            piece = _Piece(token, span.font, span.size, span.url)
            if pending_space or not words:
                words.append(_Word([piece], space_before=pending_space and bool(words)))
            else:
                words[-1].pieces.append(piece)
            pending_space = False
    return words


def _split_long(word: _Word, width: float) -> list[_Word]:
    """Break a word wider than a whole line into chunks (URLs, very long identifiers)."""
    out: list[_Word] = []
    current: list[_Piece] = []
    used = 0.0
    for piece in word.pieces:
        chunk = ""
        for ch in piece.text:
            w = text_width(ch, piece.font, piece.size)
            if used + w > width and (chunk or current):
                if chunk:
                    current.append(_Piece(chunk, piece.font, piece.size, piece.url))
                out.append(_Word(current, space_before=not out and word.space_before))
                current, chunk, used = [], "", 0.0
            chunk += ch
            used += w
        if chunk:
            current.append(_Piece(chunk, piece.font, piece.size, piece.url))
    if current:
        out.append(_Word(current, space_before=not out and word.space_before))
    return out


def wrap(
    spans: list[Span], width: float, *, first_indent: float = 0.0, next_indent: float = 0.0
) -> list[list[_Placed]]:
    """Greedy line filling. Returns lines of placed runs with x offsets from the left edge."""
    lines: list[list[_Placed]] = []
    line: list[_Placed] = []
    x = first_indent
    for word in _words(spans):
        indent = first_indent if not lines else next_indent
        candidates = (
            [word] if word.width <= width - min(first_indent, next_indent) else _split_long(word, width - indent)
        )
        for part in candidates:
            space = text_width(" ", part.pieces[0].font, part.pieces[0].size) if line and part.space_before else 0.0
            if line and x + space + part.width > width:
                lines.append(line)
                line, x, space = [], next_indent, 0.0
            x += space
            if space and line:
                line[-1].text += " "
            for piece in part.pieces:
                prev = line[-1] if line else None
                if prev and prev.font == piece.font and prev.size == piece.size and prev.url == piece.url:
                    prev.text += piece.text
                else:
                    line.append(_Placed(x, piece.text, piece.font, piece.size, piece.url))
                x += piece.width
    if line:
        lines.append(line)
    for placed_line in lines:
        for run in placed_line:
            run.text = run.text.rstrip() if run is placed_line[-1] else run.text
    return lines


def _line_width(line: list[_Placed]) -> float:
    if not line:
        return 0.0
    last = line[-1]
    return last.x + text_width(last.text, last.font, last.size) - line[0].x


# Rows, groups, pagination ------------------------------------------------------------------------


@dataclass
class _Row:
    leading: float
    ascent: float
    space_before: float = 0.0
    ops: list[DrawOp] = field(default_factory=list)  # y relative to the baseline


@dataclass
class _Group:
    rows: list[_Row]
    keep_with_next: bool = False

    def height(self, at_top: bool) -> float:
        total = sum(r.leading + r.space_before for r in self.rows)
        return total - (self.rows[0].space_before if at_top and self.rows else 0.0)


def _text_row(line: list[_Placed], left: float, *, leading: float, space_before: float = 0.0) -> _Row:
    size = max((r.size for r in line), default=MIN_FONT_PT)
    row = _Row(leading=leading, ascent=size * 0.78, space_before=space_before)
    for run in line:
        if not run.text:
            continue
        row.ops.append(DrawOp("text", left + run.x, 0.0, text=run.text, font=run.font, size=run.size))
        if run.url:
            width = text_width(run.text, run.font, run.size)
            row.ops.append(
                DrawOp("link", left + run.x, -run.size * 0.22, x2=left + run.x + width, y2=run.size * 0.8, url=run.url)
            )
    return row


def _centered(line: list[_Placed], left: float, width: float) -> list[_Placed]:
    shift = max(0.0, (width - _line_width(line)) / 2) - (line[0].x if line else 0.0)
    return [_Placed(r.x + shift, r.text, r.font, r.size, r.url) for r in line]


def _display_url(url: str) -> str:
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", url).rstrip("/")


class _Builder:
    def __init__(self, document: ResumeDocument, body: float, page_width: float, margin: float) -> None:
        self.doc = document
        self.body = body
        self.left = margin
        self.width = page_width - 2 * margin
        self.leading = body * 1.25
        self.text = _Collector()
        self.groups: list[_Group] = []

    def spans_line(self, spans: list[Span], **kwargs: Any) -> list[list[_Placed]]:
        return wrap([Span(self.text.clean(s.text), s.font, s.size, s.url) for s in spans], self.width, **kwargs)

    def header(self) -> None:
        contact = self.doc.contact
        rows: list[_Row] = []
        if contact.name:
            for line in self.spans_line([Span(contact.name, "bold", NAME_PT)]):
                rows.append(_text_row(_centered(line, 0.0, self.width), self.left, leading=NAME_PT * 1.25))
        segments: list[Span] = []
        values: list[tuple[str, str | None]] = []
        if contact.email:
            values.append((contact.email, f"mailto:{contact.email}"))
        if contact.phone:
            values.append((contact.phone, None))
        if contact.location:
            values.append((contact.location, None))
        values.extend((_display_url(link.url), link.url) for link in contact.links)
        for n, (value, url) in enumerate(values):
            if n:
                segments.append(Span(CONTACT_SEPARATOR, "regular", self.body))
            segments.append(Span(value, "regular", self.body, url))
        if segments:
            for line in self.spans_line(segments):
                rows.append(_text_row(_centered(line, 0.0, self.width), self.left, leading=self.leading))
        if rows:
            self.groups.append(_Group(rows))

    def heading(self, title: str) -> None:
        line = self.spans_line([Span(title.upper(), "bold", HEADING_PT)])[0]
        row = _text_row(line, self.left, leading=HEADING_PT * 1.2 + 3.0, space_before=8.0)
        row.ops.append(DrawOp("rule", self.left, -3.0, x2=self.left + self.width, y2=-3.0, size=0.6))
        self.groups.append(_Group([row], keep_with_next=True))

    def paragraph_rows(self, text: str, *, space_before: float = 0.0) -> list[_Row]:
        rows = []
        for n, line in enumerate(self.spans_line([Span(text, "regular", self.body)])):
            rows.append(_text_row(line, self.left, leading=self.leading, space_before=space_before if n == 0 else 0))
        return rows

    def bullet_rows(self, text: str) -> list[_Row]:
        lines = self.spans_line([Span(text, "regular", self.body)], first_indent=TEXT_INDENT, next_indent=TEXT_INDENT)
        rows = [_text_row(line, self.left, leading=self.leading) for line in lines]
        if rows:
            rows[0].ops.insert(0, DrawOp("text", self.left + BULLET_INDENT, 0.0, text=BULLET, size=self.body))
            rows[0].space_before = 1.0
        return rows

    def skills_item(self, item: Item) -> None:
        if not item.tags:
            return
        spans = [Span(f"{item.heading}: ", "bold", self.body), Span(", ".join(item.tags), "regular", self.body)]
        lines = self.spans_line(spans, next_indent=TEXT_INDENT)
        self.groups.append(_Group([_text_row(line, self.left, leading=self.leading) for line in lines]))

    def item(self, item: Item, first: bool) -> None:
        rows: list[_Row] = []
        space = 0.0 if first else 4.0
        if item.heading:
            meta = self.text.clean(item.meta or "")
            meta_width = text_width(meta, "regular", self.body) if meta else 0.0
            room = self.width - (meta_width + 12.0 if meta else 0.0)
            spans = [Span(self.text.clean(item.heading), "bold", self.body)]
            lines = wrap(spans, max(room, self.width * 0.4))
            for n, line in enumerate(lines):
                row = _text_row(line, self.left, leading=self.leading, space_before=space if n == 0 else 0.0)
                if n == 0 and meta:
                    x = self.left + self.width - meta_width
                    row.ops.append(DrawOp("text", x, 0.0, text=meta, size=self.body))
                rows.append(row)
        elif item.meta:
            rows.extend(self.paragraph_rows(item.meta, space_before=space))
        sub: list[Span] = []
        if item.subheading:
            sub.append(Span(item.subheading, "regular", self.body))
        if item.url:
            if sub:
                sub.append(Span(CONTACT_SEPARATOR, "regular", self.body))
            sub.append(Span(_display_url(item.url), "regular", self.body, item.url))
        if sub:
            for line in self.spans_line(sub):
                rows.append(_text_row(line, self.left, leading=self.leading))
        bullets = [self.bullet_rows(b.text) for b in item.bullets if b.text.strip()]
        if bullets:
            if not rows:
                bullets[0][0].space_before = space
            rows.extend(bullets.pop(0))
        if rows:
            self.groups.append(_Group(rows))
        for bullet in bullets:
            self.groups.append(_Group(bullet))

    def build(self) -> list[_Group]:
        self.header()
        if self.doc.summary and self.doc.summary.text.strip():
            self.heading(SECTION_TITLES["summary"])
            self.groups.append(_Group(self.paragraph_rows(self.doc.summary.text)))
        for section in self.doc.sections:
            items = [i for i in section.items if i.tags or i.bullets or i.heading]
            if not items:
                continue
            self.heading(section.title)
            for n, item in enumerate(items):
                if section.key == "skills":
                    self.skills_item(item)
                else:
                    self.item(item, first=n == 0)
        return self.groups


def _merge_keep_with_next(groups: list[_Group]) -> list[_Group]:
    merged: list[_Group] = []
    carry: list[_Row] = []
    for group in groups:
        if group.keep_with_next:
            carry.extend(group.rows)
            continue
        merged.append(_Group([*carry, *group.rows]))
        carry = []
    if carry:  # a heading with nothing after it
        merged.append(_Group(carry))
    return merged


def layout_document(
    document: ResumeDocument, *, font_size_pt: float, margin_in: float, page_limit: int | None = None
) -> Layout:
    if font_size_pt < MIN_FONT_PT:
        raise ValueError(f"Body text cannot be smaller than {MIN_FONT_PT} pt.")
    if margin_in < MIN_MARGIN_IN:
        raise ValueError(f"Margins cannot be smaller than {MIN_MARGIN_IN} in.")
    page_width, page_height = PAGE_SIZES_PT.get(document.page_size, PAGE_SIZES_PT["A4"])
    margin = margin_in * 72.0
    builder = _Builder(document, font_size_pt, page_width, margin)
    groups = _merge_keep_with_next(builder.build())

    pages: list[list[DrawOp]] = [[]]
    top, bottom = page_height - margin, margin
    cursor = top
    overflow = 0

    def place(row: _Row) -> None:
        nonlocal cursor, overflow
        space = 0.0 if cursor == top else row.space_before
        baseline = cursor - space - row.ascent
        for op in row.ops:
            pages[-1].append(
                DrawOp(op.kind, op.x, op.y + baseline, op.text, op.font, op.size, op.x2, op.y2 + baseline, op.url)
            )
        cursor -= space + row.leading
        if page_limit is not None and len(pages) > page_limit:
            overflow += 1

    def new_page() -> None:
        nonlocal cursor
        pages.append([])
        cursor = top

    for group in groups:
        at_top = cursor == top
        if cursor - group.height(at_top) < bottom and not at_top:
            new_page()
        for row in group.rows:
            space = 0.0 if cursor == top else row.space_before
            if cursor - space - row.leading < bottom and cursor != top:
                new_page()
            place(row)
    if not pages[-1] and len(pages) > 1:
        pages.pop()
    return Layout(
        pages=pages,
        page_count=len(pages),
        font_size_pt=font_size_pt,
        margin_in=margin_in,
        overflow_lines=overflow,
        page_width=page_width,
        page_height=page_height,
        page_limit=page_limit,
        unsupported_chars=tuple(builder.text.unsupported),
    )


def fit(document: ResumeDocument, page_limit: int) -> Layout:
    """The largest font and margin (from ``FIT_STEPS``) that fit ``page_limit`` pages, never below minimums.

    When nothing fits, the layout at the minimums is returned with ``fits == False``.
    """
    layout: Layout | None = None
    for size, margin in FIT_STEPS:
        layout = layout_document(document, font_size_pt=size, margin_in=margin, page_limit=page_limit)
        if layout.fits:
            return layout
    assert layout is not None  # noqa: S101 - FIT_STEPS is not empty
    return layout
