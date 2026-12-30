from __future__ import annotations

import importlib.util

import pytest

from apps.resumes.extraction.file_validation import FileKind
from apps.resumes.extraction.text_extraction import ExtractionError, extract_text, normalize_text
from tests.helpers.docx import build_docx, hyperlink_paragraph, paragraph, table
from tests.helpers.pdf import build_pdf


def test_normalize_text_unifies_bullets_whitespace_and_blank_lines() -> None:
    raw = "\ufeffName\r\n\r\n\r\n\u25aa  First\u00a0point\n- second point\n* third\n1. fourth\n\u200bplain   text  \n\n"
    assert normalize_text(raw) == "Name\n\n• First point\n• second point\n• third\n• fourth\nplain text"


def test_normalize_text_keeps_negative_numbers() -> None:
    assert normalize_text("-5 degrees") == "-5 degrees"


def test_docx_paragraphs_lists_tables_and_header() -> None:
    body = (
        paragraph("EXPERIENCE")
        + paragraph("Built APIs", bullet=True)
        + table([["Skills", "Python, Django"], ["", "React"]])
        + hyperlink_paragraph("LinkedIn", "rId5")
    )
    data = build_docx(
        body,
        header_xml=paragraph("Jane Example | jane@example.com"),
        links={"rId5": "https://www.linkedin.com/in/jane-example"},
    )
    result = extract_text(data, FileKind.DOCX)
    assert result.lines == [
        "Jane Example | jane@example.com",
        "EXPERIENCE",
        "• Built APIs",
        "Skills | Python, Django",
        "React",
        "LinkedIn",
    ]
    assert result.links == ("https://www.linkedin.com/in/jane-example",)
    assert result.warnings == ()


def test_nearly_empty_document_warns() -> None:
    assert extract_text(build_docx(paragraph("Hi")), FileKind.DOCX).warnings == ("little_or_no_text",)


def test_docx_with_doctype_is_refused() -> None:
    data = build_docx(paragraph("x"), doctype='<!DOCTYPE lolz [<!ENTITY lol "lol">]>')
    with pytest.raises(ExtractionError) as excinfo:
        extract_text(data, FileKind.DOCX)
    assert excinfo.value.code == "unsafe_xml"


def test_text_file_decoding() -> None:
    result = extract_text("Ünïcödé résumé\nLine two".encode("utf-16"), FileKind.TXT)
    assert result.lines == ["Ünïcödé résumé", "Line two"]


HAS_PYPDF = importlib.util.find_spec("pypdf") is not None


@pytest.mark.skipif(not HAS_PYPDF, reason="pypdf not installed")
def test_pdf_text_and_links() -> None:
    data = build_pdf(
        ["Jane Example", "jane@example.com", "SKILLS", "Python, Django (REST)"],
        link="https://github.com/jane-example",
    )
    result = extract_text(data, FileKind.PDF)
    assert result.page_count == 1
    assert result.lines[:4] == ["Jane Example", "jane@example.com", "SKILLS", "Python, Django (REST)"]
    assert result.links == ("https://github.com/jane-example",)


@pytest.mark.skipif(HAS_PYPDF, reason="pypdf installed")
def test_pdf_without_backend_reports_unavailable() -> None:
    with pytest.raises(ExtractionError) as excinfo:
        extract_text(b"%PDF-1.4\n%%EOF", FileKind.PDF)
    assert excinfo.value.code == "pdf_backend_unavailable"
