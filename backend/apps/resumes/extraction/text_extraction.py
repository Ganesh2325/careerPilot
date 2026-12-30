"""Plain-text extraction with stable line numbers.

DOCX is parsed with the standard library. PDF uses pypdf when it is installed and
reports ``pdf_backend_unavailable`` otherwise. Scanned PDFs without a text layer
produce a warning because OCR is not supported.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from xml.etree import ElementTree

from .file_validation import FileKind, decode_text

MAX_PDF_PAGES = 20

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_HYPERLINK_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"

BULLET = "• "
_BULLET_PREFIX = re.compile(r"^\s*(?:[•▪●◦‣∙·■□➢➤►▶✓✔\-*–]|\d{1,2}[.)])\s+")
_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


class ExtractionError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ExtractedText:
    text: str
    kind: FileKind
    page_count: int | None = None
    links: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def lines(self) -> list[str]:
        return self.text.split("\n")


def extract_text(data: bytes, kind: FileKind) -> ExtractedText:
    if kind is FileKind.DOCX:
        raw, links, pages = _extract_docx(data), _docx_links(data), None
    elif kind is FileKind.PDF:
        raw, links, pages = _extract_pdf(data)
    else:
        decoded = decode_text(data)
        if decoded is None:
            raise ExtractionError("decode_failed", "The text file is not valid UTF-8 or UTF-16.")
        raw, links, pages = decoded, [], None

    text = normalize_text(raw)
    warnings: list[str] = []
    if len(text.replace("\n", "").strip()) < 50:
        warnings.append("little_or_no_text" if kind is not FileKind.PDF else "no_text_layer")
    return ExtractedText(text=text, kind=kind, page_count=pages, links=tuple(links), warnings=tuple(warnings))


def normalize_text(raw: str) -> str:
    """Normalize whitespace, bullets, and Unicode so line numbers are stable and comparable."""
    text = unicodedata.normalize("NFKC", raw).translate(_ZERO_WIDTH)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    lines: list[str] = []
    blank_run = 0
    for line in text.split("\n"):
        line = re.sub(r"[ \t]+", " ", line).strip()
        if not line:
            blank_run += 1
            if blank_run > 1 or not lines:
                continue
            lines.append("")
            continue
        blank_run = 0
        if _BULLET_PREFIX.match(line) and not re.match(r"^\s*-\d", line):
            line = BULLET + _BULLET_PREFIX.sub("", line, count=1)
        lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def _read_xml(archive: zipfile.ZipFile, name: str) -> ElementTree.Element | None:
    try:
        payload = archive.read(name)
    except KeyError:
        return None
    # Word never emits a DTD. Refusing one rules out entity-expansion attacks.
    if b"<!DOCTYPE" in payload[:4096].upper():
        raise ExtractionError("unsafe_xml", "The document contains unsupported XML declarations.")
    try:
        # Safe without defusedxml: DTDs are refused above, so no entity expansion can occur.
        return ElementTree.fromstring(payload)  # noqa: S314
    except ElementTree.ParseError as exc:
        raise ExtractionError("corrupt_file", "The document XML could not be read.") from exc


def _paragraph_text(paragraph: ElementTree.Element) -> str:
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{_W}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{_W}tab":
            parts.append("\t")
        elif node.tag in (f"{_W}br", f"{_W}cr"):
            parts.append("\n")
    text = "".join(parts)
    is_list_item = paragraph.find(f"{_W}pPr/{_W}numPr") is not None
    if is_list_item and text.strip():
        return BULLET + text.strip()
    return text


def _block_lines(container: ElementTree.Element) -> list[str]:
    lines: list[str] = []
    for child in container:
        if child.tag == f"{_W}p":
            lines.append(_paragraph_text(child))
        elif child.tag == f"{_W}tbl":
            for row in child.iter(f"{_W}tr"):
                cells = []
                for cell in row.findall(f"{_W}tc"):
                    cell_text = " ".join(t for t in (_paragraph_text(p).strip() for p in cell.iter(f"{_W}p")) if t)
                    if cell_text:
                        cells.append(cell_text)
                if cells:
                    lines.append(" | ".join(cells))
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                lines.extend(_block_lines(content))
    return lines


def _extract_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        document = _read_xml(archive, "word/document.xml")
        if document is None:
            raise ExtractionError("corrupt_file", "The document body is missing.")
        body = document.find(f"{_W}body")
        lines: list[str] = []
        # Contact details are often placed in the page header.
        for name in sorted(n for n in archive.namelist() if re.fullmatch(r"word/header\d*\.xml", n)):
            header = _read_xml(archive, name)
            if header is not None:
                lines.extend(line for line in _block_lines(header) if line.strip())
        if body is not None:
            lines.extend(_block_lines(body))
    return "\n".join(lines)


def _docx_links(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        rels = _read_xml(archive, "word/_rels/document.xml.rels")
    if rels is None:
        return []
    links = []
    for rel in rels.iter(f"{_REL}Relationship"):
        target = rel.get("Target", "")
        is_external_link = rel.get("Type") == _HYPERLINK_REL and rel.get("TargetMode") == "External"
        if is_external_link and target.lower().startswith(("http://", "https://", "mailto:")):
            links.append(target)
    return list(dict.fromkeys(links))


def _extract_pdf(data: bytes) -> tuple[str, list[str], int]:
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as exc:  # pragma: no cover - depends on installed packages
        raise ExtractionError("pdf_backend_unavailable", "PDF extraction is not available on this server.") from exc

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractionError("encrypted", "Password-protected PDFs are not supported.")
        page_count = len(reader.pages)
        if page_count > MAX_PDF_PAGES:
            raise ExtractionError("too_many_pages", f"Resumes longer than {MAX_PDF_PAGES} pages are not supported.")
        texts: list[str] = []
        links: list[str] = []
        for page in reader.pages:
            texts.append(page.extract_text() or "")
            for annotation in page.get("/Annots") or []:
                action = annotation.get_object().get("/A") or {}
                uri = action.get("/URI")
                if isinstance(uri, str) and uri.lower().startswith(("http://", "https://", "mailto:")):
                    links.append(uri)
    except PdfReadError as exc:  # pragma: no cover - depends on installed packages
        raise ExtractionError("corrupt_file", "The PDF could not be read.") from exc
    return "\n".join(texts), list(dict.fromkeys(links)), page_count
