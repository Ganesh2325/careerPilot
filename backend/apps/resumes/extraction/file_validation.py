"""Content-based validation of uploaded resume files.

The extension must match the detected content. Macro-enabled, encrypted, and
oversized-when-decompressed Office files are rejected before any parsing.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath

MAX_RESUME_BYTES = 5 * 1024 * 1024
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_DOCX_ENTRIES = 1000
MAX_DOCX_COMPRESSION_RATIO = 100

_DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_DOCM_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"


class FileKind(StrEnum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"


MIME_TYPES = {
    FileKind.PDF: "application/pdf",
    FileKind.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileKind.TXT: "text/plain",
}

_EXTENSIONS = {".pdf": FileKind.PDF, ".docx": FileKind.DOCX, ".txt": FileKind.TXT}


class FileValidationError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class DetectedFile:
    kind: FileKind
    mime_type: str
    size: int


def detect_resume_file(data: bytes, filename: str, *, max_bytes: int = MAX_RESUME_BYTES) -> DetectedFile:
    if not data:
        raise FileValidationError("empty_file", "The file is empty.")
    if len(data) > max_bytes:
        raise FileValidationError("file_too_large", f"The file is larger than {max_bytes // (1024 * 1024)} MB.")

    extension = PurePath(filename).suffix.lower()
    if extension in {".docm", ".dotm"}:
        raise FileValidationError("macro_enabled", "Macro-enabled Word files are not accepted.")
    if extension == ".doc":
        raise FileValidationError("unsupported_type", "Legacy .doc files are not supported. Save as DOCX or PDF.")
    expected = _EXTENSIONS.get(extension)
    if expected is None:
        raise FileValidationError("unsupported_type", "Upload a PDF, DOCX, or TXT file.")

    actual = _sniff(data)
    if actual is None:
        raise FileValidationError("unrecognized_content", "The file content is not a readable PDF, DOCX, or text file.")
    if actual is not expected:
        raise FileValidationError(
            "type_mismatch", f"The file extension is {extension} but the content is {actual.value}."
        )

    if actual is FileKind.DOCX:
        _check_docx_container(data)
    return DetectedFile(kind=actual, mime_type=MIME_TYPES[actual], size=len(data))


def _sniff(data: bytes) -> FileKind | None:
    # The PDF header may be preceded by up to 1 KB of junk according to common reader behavior.
    if b"%PDF-" in data[:1024]:
        return FileKind.PDF
    if data.startswith(b"PK\x03\x04"):
        return FileKind.DOCX
    if _looks_like_text(data):
        return FileKind.TXT
    return None


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False
    text = decode_text(data)
    if text is None:
        return False
    sample = text[:4096]
    if not sample.strip():
        return False
    printable = sum(1 for ch in sample if ch.isprintable() or ch in "\n\r\t")
    return printable / len(sample) >= 0.95


def decode_text(data: bytes) -> str | None:
    for encoding in ("utf-8-sig", "utf-16"):
        if encoding == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def _check_docx_container(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise FileValidationError("corrupt_file", "The DOCX file is damaged.") from exc

    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_DOCX_ENTRIES:
            raise FileValidationError("archive_too_complex", "The DOCX file contains too many parts.")
        total = 0
        for entry in entries:
            if entry.flag_bits & 0x1:
                raise FileValidationError("encrypted", "Password-protected documents are not supported.")
            total += entry.file_size
            if entry.compress_size and entry.file_size / entry.compress_size > MAX_DOCX_COMPRESSION_RATIO:
                raise FileValidationError("archive_too_large", "The DOCX file expands to an unsafe size.")
        if total > MAX_DOCX_UNCOMPRESSED_BYTES:
            raise FileValidationError("archive_too_large", "The DOCX file expands to an unsafe size.")

        names = {entry.filename for entry in entries}
        if "[Content_Types].xml" not in names or "word/document.xml" not in names:
            raise FileValidationError("unrecognized_content", "The file is a ZIP archive but not a Word document.")
        if any(name.lower().endswith("vbaproject.bin") for name in names):
            raise FileValidationError("macro_enabled", "Macro-enabled Word files are not accepted.")
        content_types = archive.read("[Content_Types].xml").decode("utf-8", errors="replace")
        if _DOCM_MAIN in content_types:
            raise FileValidationError("macro_enabled", "Macro-enabled Word files are not accepted.")
        if _DOCX_MAIN not in content_types:
            raise FileValidationError("unrecognized_content", "The file is not a standard Word document.")
