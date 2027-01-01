"""Resume rendering: document contract, Helvetica metrics, layout, PDF, DOCX, and plain text.

Framework-free (no Django imports) and standard library only, so it is unit-tested in isolation and
type-checked strictly.
"""

from __future__ import annotations

from .document import (
    PAGE_SIZES,
    SECTION_KEYS,
    SECTION_TITLES,
    Bullet,
    Contact,
    Item,
    Link,
    ResumeDocument,
    Section,
    Summary,
)
from .docx import render_docx
from .layout import FIT_STEPS, MIN_FONT_PT, MIN_MARGIN_IN, Layout, fit, layout_document
from .letter import layout_letter, render_letter_docx
from .pdf import render_pdf
from .text import render_text

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_MIME = "application/pdf"

__all__ = [
    "DOCX_MIME",
    "FIT_STEPS",
    "MIN_FONT_PT",
    "MIN_MARGIN_IN",
    "PAGE_SIZES",
    "PDF_MIME",
    "SECTION_KEYS",
    "SECTION_TITLES",
    "Bullet",
    "Contact",
    "Item",
    "Layout",
    "Link",
    "ResumeDocument",
    "Section",
    "Summary",
    "fit",
    "layout_document",
    "layout_letter",
    "render_docx",
    "render_letter_docx",
    "render_pdf",
    "render_text",
]
