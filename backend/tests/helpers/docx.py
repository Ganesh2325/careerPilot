"""Build minimal DOCX files in memory for tests, without third-party packages."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DOCX_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
DOCM_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"


def paragraph(text: str, *, bullet: bool = False) -> str:
    props = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>' if bullet else ""
    return f'<w:p>{props}<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def table(rows: list[list[str]]) -> str:
    body = "".join("<w:tr>" + "".join(f"<w:tc>{paragraph(c)}</w:tc>" for c in row) + "</w:tr>" for row in rows)
    return f"<w:tbl>{body}</w:tbl>"


def hyperlink_paragraph(text: str, rel_id: str) -> str:
    return f'<w:p><w:hyperlink r:id="{rel_id}"><w:r><w:t>{escape(text)}</w:t></w:r></w:hyperlink></w:p>'


def build_docx(
    body_xml: str,
    *,
    header_xml: str | None = None,
    links: dict[str, str] | None = None,
    main_content_type: str = DOCX_MAIN,
    extra_files: dict[str, bytes] | None = None,
    doctype: str = "",
) -> bytes:
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/word/document.xml" ContentType="{main_content_type}"/>'
        "</Types>"
    )
    document = (
        f'<?xml version="1.0" encoding="UTF-8"?>{doctype}'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:body>{body_xml}</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", document)
        if header_xml is not None:
            archive.writestr("word/header1.xml", f'<w:hdr xmlns:w="{W_NS}" xmlns:r="{R_NS}">{header_xml}</w:hdr>')
        if links:
            rels = "".join(
                f'<Relationship Id="{rid}" Type="{R_NS}/hyperlink" Target="{escape(url)}" TargetMode="External"/>'
                for rid, url in links.items()
            )
            archive.writestr(
                "word/_rels/document.xml.rels",
                f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}'
                "</Relationships>",
            )
        for name, payload in (extra_files or {}).items():
            archive.writestr(name, payload)
    return buffer.getvalue()
