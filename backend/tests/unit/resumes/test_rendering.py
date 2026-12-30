"""Rendering: Helvetica metrics, wrapping, pagination, fit minimums, PDF and DOCX output. No Django."""

from __future__ import annotations

import io
import zipfile

import pytest
from pypdf import PdfReader

from apps.resumes.extraction.file_validation import FileKind, detect_resume_file
from apps.resumes.extraction.text_extraction import extract_text
from apps.resumes.rendering import (
    FIT_STEPS,
    MIN_FONT_PT,
    MIN_MARGIN_IN,
    Bullet,
    Contact,
    Item,
    Link,
    ResumeDocument,
    Section,
    Summary,
    fit,
    layout_document,
    render_docx,
    render_pdf,
    render_text,
)
from apps.resumes.rendering.layout import Span, wrap
from apps.resumes.rendering.metrics import text_width, to_winansi


def sample(bullets_per_item: int = 2, projects: int = 2, page_size: str = "A4") -> ResumeDocument:
    items = [
        Item(
            id=f"p{n}",
            fact_id=f"p{n}",
            heading=f"Project {n}",
            subheading="Java, Spring Boot",
            url=f"https://github.com/aarav/p{n}" if n == 0 else None,
            bullets=[
                Bullet(f"p{n}:b{b}", f"Built feature {b} of project {n} with Spring Boot and PostgreSQL.", f"p{n}")
                for b in range(bullets_per_item)
            ],
            tags=["Java", "Spring Boot"],
        )
        for n in range(projects)
    ]
    return ResumeDocument(
        page_size=page_size,
        contact=Contact(
            name="Aarav Mehta",
            email="aarav@example.com",
            phone="+91 98765 43210",
            location="Pune, India",
            links=[Link("github", "https://github.com/aarav")],
        ),
        summary=Summary("Backend developer – “clean” APIs…", ["s1"]),
        sections=[
            Section("skills", "Skills", [Item("skills:pl", None, "Languages", tags=["Java", "Python", "SQL"])]),
            Section(
                "experience",
                "Experience",
                [
                    Item(
                        "e1",
                        "e1",
                        "Backend Intern",
                        "Example Corp, Pune",
                        "Jan 2026 – Jun 2026",
                        bullets=[Bullet("e1:b0", "Designed 6 REST endpoints with Django and Python.", "e1")],
                    )
                ],
            ),
            Section("projects", "Projects", items),
        ],
    )


# Metrics ----------------------------------------------------------------------------------------


def test_helvetica_widths_match_afm_values() -> None:
    assert text_width("a", "regular", 1000) == 556
    assert text_width("i", "regular", 1000) == 222
    assert text_width("W", "regular", 1000) == 944
    assert text_width("i", "bold", 1000) == 278
    assert text_width("m", "bold", 1000) == 889
    assert text_width("–", "regular", 1000) == 556  # en dash
    assert text_width("•", "regular", 1000) == 350
    assert text_width("é", "regular", 1000) == 556
    assert text_width("Hello", "regular", 10) == pytest.approx((722 + 556 + 222 + 222 + 556) / 100)


def test_to_winansi_keeps_dashes_quotes_and_reports_lost_characters() -> None:
    kept = to_winansi("A – B — “c” ‘d’ • e… café")
    assert kept.text == "A – B — “c” ‘d’ • e… café"
    assert kept.unsupported == ()
    mapped = to_winansi("≥ 3 → done ‐ ok ő")
    assert mapped.text == ">= 3 -> done - ok o"
    assert mapped.unsupported == ()
    lost = to_winansi("Name 张伟 ✨")
    assert lost.text == "Name ?? ?"
    assert set(lost.unsupported) == {"张", "伟", "✨"}


def test_wrap_fills_lines_within_width_and_keeps_fonts() -> None:
    lines = wrap([Span("Languages: ", "bold", 10), Span("Java, Python, SQL, " * 8, "regular", 10)], 200)
    assert len(lines) > 1
    assert lines[0][0].font == "bold"
    for line in lines:
        last = line[-1]
        assert last.x + text_width(last.text, last.font, last.size) <= 200 + 0.01
    words = " ".join(run.text for line in lines for run in line).split()
    assert words[0] == "Languages:"
    assert words.count("Java,") == 8


def test_wrap_breaks_words_longer_than_a_line() -> None:
    lines = wrap([Span("x" * 200, "regular", 10)], 100)
    assert len(lines) >= 3
    assert "".join(run.text for line in lines for run in line) == "x" * 200


# Layout -----------------------------------------------------------------------------------------


def test_layout_is_deterministic_and_single_page_for_short_documents() -> None:
    a = layout_document(sample(), font_size_pt=10.5, margin_in=0.7, page_limit=1)
    b = layout_document(sample(), font_size_pt=10.5, margin_in=0.7, page_limit=1)
    assert a.pages == b.pages
    assert a.page_count == 1
    assert a.fits
    assert a.overflow_lines == 0
    texts = a.texts()
    assert texts[0] == "Aarav Mehta"
    assert "SKILLS" in texts
    assert "EXPERIENCE" in texts
    assert "PROJECTS" in texts
    assert any(op.kind == "rule" for op in a.pages[0])
    links = {op.url for op in a.pages[0] if op.kind == "link"}
    assert links == {"mailto:aarav@example.com", "https://github.com/aarav", "https://github.com/aarav/p0"}
    # Dates are right-aligned at the margin.
    meta = next(op for op in a.pages[0] if op.text == "Jan 2026 – Jun 2026")
    assert meta.x + text_width(meta.text, "regular", 10.5) == pytest.approx(595 - 0.7 * 72, abs=0.01)


def test_pagination_never_orphans_a_heading_and_keeps_text_inside_margins() -> None:
    doc = sample(bullets_per_item=6, projects=12)
    layout = layout_document(doc, font_size_pt=10.5, margin_in=0.7, page_limit=1)
    assert layout.page_count >= 2
    assert not layout.fits
    assert layout.overflow_lines > 0
    margin = 0.7 * 72
    for page in layout.pages:
        texts = [op for op in page if op.kind == "text"]
        assert all(margin - 3 <= op.y <= 842 - margin for op in texts)
        last = texts[-1]
        # The last line of a page is never a section heading or an item heading without its first bullet.
        assert last.text not in ("PROJECTS", "EXPERIENCE", "SKILLS")
        assert not last.text.startswith("Project ")
    assert layout.summary() == {
        "page_count": layout.page_count,
        "page_limit": 1,
        "font_size_pt": 10.5,
        "margin_in": 0.7,
        "fits": False,
    }


def test_fit_shrinks_margins_then_font_and_never_below_minimums() -> None:
    doc = sample(bullets_per_item=3, projects=6)
    roomy = fit(doc, 3)
    assert (roomy.font_size_pt, roomy.margin_in) == FIT_STEPS[0]
    sizes = []
    for extra in range(1, 30):
        layout = fit(sample(bullets_per_item=3, projects=6 + extra), 1)
        sizes.append((layout.font_size_pt, layout.margin_in, layout.fits))
        assert layout.font_size_pt >= MIN_FONT_PT
        assert layout.margin_in >= MIN_MARGIN_IN
    assert any(not f for *_, f in sizes)
    assert sizes[-1][:2] == (10.0, 0.5)  # gave up at the minimums
    with pytest.raises(ValueError, match="10"):
        layout_document(doc, font_size_pt=9.5, margin_in=0.7)
    with pytest.raises(ValueError, match=r"0\.5"):
        layout_document(doc, font_size_pt=10, margin_in=0.4)


def test_letter_page_size() -> None:
    layout = fit(sample(page_size="LETTER"), 1)
    assert (layout.page_width, layout.page_height) == (612.0, 792.0)


# PDF --------------------------------------------------------------------------------------------


def test_pdf_is_valid_and_text_is_extractable() -> None:
    doc = sample(bullets_per_item=6, projects=12)
    layout = fit(doc, 2)
    data = render_pdf(layout, title="Aarav Mehta resume", author="Aarav Mehta")
    assert data.startswith(b"%PDF-1.4")
    reader = PdfReader(io.BytesIO(data), strict=True)
    assert len(reader.pages) == layout.page_count
    assert reader.metadata is not None
    assert reader.metadata.title == "Aarav Mehta resume"
    assert reader.metadata.producer == "CareerPilot"
    fonts = reader.pages[0]["/Resources"]["/Font"]
    assert {fonts[k]["/BaseFont"] for k in fonts} == {"/Helvetica", "/Helvetica-Bold"}
    assert {fonts[k]["/Encoding"] for k in fonts} == {"/WinAnsiEncoding"}

    extracted = extract_text(data, FileKind.PDF)
    assert extracted.page_count == layout.page_count
    text = " ".join(extracted.text.split())
    assert "Aarav Mehta" in text
    for heading in ("SUMMARY", "SKILLS", "EXPERIENCE", "PROJECTS"):
        assert heading in text
    for _, _, bullet in doc.bullets():
        assert bullet.text in text
    assert "Backend developer – “clean” APIs" in text
    assert set(extracted.links) == {
        "mailto:aarav@example.com",
        "https://github.com/aarav",
        "https://github.com/aarav/p0",
    }
    # Byte-exact xref: every offset points at "N 0 obj".
    xref_at = int(data.rsplit(b"startxref\n", 1)[1].split(b"\n", 1)[0])
    rows = data[xref_at:].split(b"\n")[3:]
    for number, row in enumerate(rows[: int(data[xref_at:].split(b"\n")[1].split()[1]) - 1], start=1):
        offset = int(row[:10])
        assert data[offset:].startswith(f"{number} 0 obj".encode())


def test_pdf_escapes_parentheses_and_backslashes() -> None:
    doc = ResumeDocument(contact=Contact(name="A (B) \\ C"), sections=[])
    data = render_pdf(fit(doc, 1))
    assert "A (B) \\ C" in extract_text(data, FileKind.PDF).text


# DOCX -------------------------------------------------------------------------------------------


def test_docx_round_trips_through_the_phase0_extractor() -> None:
    doc = sample()
    layout = fit(doc, 1)
    data = render_docx(doc, font_size_pt=layout.font_size_pt, margin_in=layout.margin_in, title="Resume")
    detected = detect_resume_file(data, "resume.docx")
    assert detected.kind is FileKind.DOCX
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        assert names == {
            "[Content_Types].xml",
            "_rels/.rels",
            "word/document.xml",
            "word/styles.xml",
            "word/numbering.xml",
            "word/_rels/document.xml.rels",
            "docProps/core.xml",
        }
        body = archive.read("word/document.xml").decode()
        assert "<w:tbl" not in body
        assert "<w:drawing" not in body
        assert "txbx" not in body
        assert '<w:pgSz w:w="11906" w:h="16838"/>' in body
        assert 'w:left="1008"' in body  # 0.7 in
        styles = archive.read("word/styles.xml").decode()
        assert 'w:styleId="Normal"' in styles
        assert 'w:styleId="Heading1"' in styles
        assert '<w:sz w:val="21"/>' in styles  # 10.5 pt body
    extracted = extract_text(data, FileKind.DOCX)
    text = extracted.text
    assert text.splitlines()[0] == "Aarav Mehta"
    assert "SKILLS" in text
    assert "Languages: Java, Python, SQL" in text
    assert "Backend Intern Jan 2026 – Jun 2026" in text
    assert "• Designed 6 REST endpoints with Django and Python." in text
    assert "https://github.com/aarav" in extracted.links
    assert render_docx(doc, font_size_pt=10.5, margin_in=0.7) == render_docx(doc, font_size_pt=10.5, margin_in=0.7)


def test_plain_text_rendering() -> None:
    text = render_text(sample())
    lines = text.splitlines()
    assert lines[0] == "Aarav Mehta"
    assert lines[1] == "aarav@example.com | +91 98765 43210 | Pune, India | https://github.com/aarav"
    assert "Languages: Java, Python, SQL" in lines
    assert "Backend Intern | Jan 2026 – Jun 2026" in lines
    assert "• Designed 6 REST endpoints with Django and Python." in lines


def test_document_round_trips_through_dict() -> None:
    doc = sample()
    assert ResumeDocument.from_dict(doc.to_dict()) == doc
    assert doc.fact_ids() == {"s1", "e1", "p0", "p1"}
