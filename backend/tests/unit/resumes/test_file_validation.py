from __future__ import annotations

import io
import zipfile

import pytest

from apps.resumes.extraction.file_validation import FileKind, FileValidationError, detect_resume_file
from tests.helpers.docx import DOCM_MAIN, build_docx, paragraph

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"


def code_of(data: bytes, filename: str) -> str:
    with pytest.raises(FileValidationError) as excinfo:
        detect_resume_file(data, filename)
    return excinfo.value.code


def test_detects_pdf() -> None:
    detected = detect_resume_file(MINIMAL_PDF, "Resume.PDF")
    assert detected.kind is FileKind.PDF
    assert detected.mime_type == "application/pdf"


def test_detects_docx() -> None:
    assert detect_resume_file(build_docx(paragraph("Hello")), "cv.docx").kind is FileKind.DOCX


def test_detects_utf8_text() -> None:
    assert detect_resume_file(b"Name\nSkills: Python", "cv.txt").kind is FileKind.TXT


def test_rejects_empty_file() -> None:
    assert code_of(b"", "cv.pdf") == "empty_file"


def test_rejects_oversized_file() -> None:
    with pytest.raises(FileValidationError) as excinfo:
        detect_resume_file(MINIMAL_PDF + b"0" * 100, "cv.pdf", max_bytes=50)
    assert excinfo.value.code == "file_too_large"


@pytest.mark.parametrize("filename", ["cv.exe", "cv.html", "cv", "cv.rtf"])
def test_rejects_unsupported_extensions(filename: str) -> None:
    assert code_of(MINIMAL_PDF, filename) == "unsupported_type"


def test_rejects_legacy_doc_with_guidance() -> None:
    with pytest.raises(FileValidationError, match="Save as DOCX or PDF"):
        detect_resume_file(b"\xd0\xcf\x11\xe0" + b"\x00" * 100, "cv.doc")


def test_rejects_extension_content_mismatch() -> None:
    assert code_of(MINIMAL_PDF, "cv.docx") == "type_mismatch"
    assert code_of(build_docx(paragraph("x")), "cv.pdf") == "type_mismatch"


def test_rejects_binary_disguised_as_text() -> None:
    assert code_of(b"\x7fELF\x02\x01\x01\x00" + bytes(range(256)), "cv.txt") == "unrecognized_content"


def test_rejects_docm_extension() -> None:
    assert code_of(build_docx(paragraph("x")), "cv.docm") == "macro_enabled"


def test_rejects_macro_content_type_even_with_docx_extension() -> None:
    assert code_of(build_docx(paragraph("x"), main_content_type=DOCM_MAIN), "cv.docx") == "macro_enabled"


def test_rejects_vba_project_part() -> None:
    data = build_docx(paragraph("x"), extra_files={"word/vbaProject.bin": b"\x00\x01"})
    assert code_of(data, "cv.docx") == "macro_enabled"


def test_rejects_zip_that_is_not_a_word_document() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("readme.txt", "hello")
    assert code_of(buffer.getvalue(), "cv.docx") == "unrecognized_content"


def test_rejects_decompression_bomb() -> None:
    data = build_docx(paragraph("x"), extra_files={"word/media/bomb.bin": b"\x00" * (5 * 1024 * 1024)})
    assert code_of(data, "cv.docx") == "archive_too_large"


def test_rejects_corrupt_zip() -> None:
    assert code_of(b"PK\x03\x04" + b"garbage" * 20, "cv.docx") == "corrupt_file"
