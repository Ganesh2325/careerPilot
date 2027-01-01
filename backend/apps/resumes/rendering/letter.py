"""PDF layout and DOCX for a plain-text cover letter, using the resume fonts, page sizes, and writers."""

from __future__ import annotations

from .docx import letter_docx
from .layout import PAGE_SIZES_PT, DrawOp, Layout, Span, wrap
from .metrics import to_winansi

FONT_PT = 11.0
MARGIN_IN = 1.0


def layout_letter(text: str, *, page_size: str = "A4") -> Layout:
    page_width, page_height = PAGE_SIZES_PT.get(page_size, PAGE_SIZES_PT["A4"])
    margin = MARGIN_IN * 72.0
    leading = FONT_PT * 1.4
    pages: list[list[DrawOp]] = [[]]
    y = page_height - margin - FONT_PT
    unsupported: dict[str, None] = {}
    for source_line in text.replace("\r\n", "\n").split("\n"):
        mapped = to_winansi(source_line)
        unsupported.update(dict.fromkeys(mapped.unsupported))
        lines = wrap([Span(mapped.text, size=FONT_PT)], page_width - 2 * margin) if mapped.text.strip() else [[]]
        for placed in lines:
            if y < margin:
                pages.append([])
                y = page_height - margin - FONT_PT
            for run in placed:
                pages[-1].append(DrawOp("text", margin + run.x, y, run.text, run.font, run.size))
            y -= leading
    return Layout(
        pages=pages,
        page_count=len(pages),
        font_size_pt=FONT_PT,
        margin_in=MARGIN_IN,
        overflow_lines=0,
        page_width=page_width,
        page_height=page_height,
        unsupported_chars=tuple(unsupported),
    )


def render_letter_docx(text: str, *, page_size: str = "A4", title: str, author: str | None = None) -> bytes:
    return letter_docx(
        text.replace("\r\n", "\n").split("\n"),
        page_size=page_size,
        font_size_pt=FONT_PT,
        margin_in=MARGIN_IN,
        title=title,
        author=author,
    )
