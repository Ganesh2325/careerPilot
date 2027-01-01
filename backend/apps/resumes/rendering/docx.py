"""DOCX writer for a ResumeDocument (standard library ``zipfile`` only).

The package holds ``[Content_Types].xml``, ``_rels/.rels``, ``word/document.xml``, ``word/styles.xml``
(Normal, Title, Heading1, Heading2, ListBullet, Hyperlink), ``word/numbering.xml`` (one bullet list),
``word/_rels/document.xml.rels`` (styles, numbering, external hyperlinks) and ``docProps/core.xml``.
Layout is one column of paragraphs: no tables, text boxes, images, headers, or footers, so applicant
tracking systems read it in order. Dates sit on the item heading line behind a right-aligned tab stop.
Page size and margins come from the same values the PDF layout used. Arial is used because it has the
same metrics as Helvetica.
"""

from __future__ import annotations

import io
import re
import zipfile
from xml.sax.saxutils import escape, quoteattr

from .document import SECTION_TITLES, Item, ResumeDocument
from .layout import CONTACT_SEPARATOR, HEADING_PT, NAME_PT, PAGE_SIZES_PT

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
HYPERLINK_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
FONT = "Arial"
# Fixed timestamp so the same document always gives the same bytes.
_ZIP_TIME = (2025, 1, 1, 0, 0, 0)
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_DOCX_PAGE = {"A4": (11906, 16838), "LETTER": (12240, 15840)}


def _t(text: str) -> str:
    return escape(_INVALID_XML.sub("", text))


def _half_points(size: float) -> int:
    return round(size * 2)


class _Body:
    def __init__(self, font_size_pt: float, text_width_twips: int) -> None:
        self.parts: list[str] = []
        self.links: list[str] = []
        self.size = _half_points(font_size_pt)
        self.text_width = text_width_twips

    def link_id(self, url: str) -> str:
        if url not in self.links:
            self.links.append(url)
        return f"rIdLink{self.links.index(url) + 1}"

    def run(self, text: str, *, bold: bool = False, size: int | None = None, style: str | None = None) -> str:
        props = []
        if style:
            props.append(f'<w:rStyle w:val="{style}"/>')
        if bold:
            props.append("<w:b/><w:bCs/>")
        if size:
            props.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>')
        rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
        return f'<w:r>{rpr}<w:t xml:space="preserve">{_t(text)}</w:t></w:r>'

    def hyperlink(self, text: str, url: str) -> str:
        return f'<w:hyperlink r:id="{self.link_id(url)}">{self.run(text, style="Hyperlink")}</w:hyperlink>'

    def paragraph(self, runs: str, *, style: str | None = None, ppr: str = "") -> None:
        style_xml = f'<w:pStyle w:val="{style}"/>' if style else ""
        props = f"<w:pPr>{style_xml}{ppr}</w:pPr>" if style_xml or ppr else ""
        self.parts.append(f"<w:p>{props}{runs}</w:p>")


def _display_url(url: str) -> str:
    return re.sub(r"^(?:https?://)?(?:www\.)?", "", url).rstrip("/")


def _item(body: _Body, item: Item, section_key: str) -> None:
    if section_key == "skills":
        if item.tags:
            body.paragraph(body.run(f"{item.heading}: ", bold=True) + body.run(", ".join(item.tags)))
        return
    if item.heading:
        runs = body.run(item.heading, bold=True)
        ppr = ""
        if item.meta:
            runs += "<w:r><w:tab/></w:r>" + body.run(item.meta)
            ppr = f'<w:tabs><w:tab w:val="right" w:pos="{body.text_width}"/></w:tabs>'
        body.paragraph(runs, style="Heading2", ppr=ppr)
    elif item.meta:
        body.paragraph(body.run(item.meta))
    sub = ""
    if item.subheading:
        sub += body.run(item.subheading)
    if item.url:
        if sub:
            sub += body.run(CONTACT_SEPARATOR)
        sub += body.hyperlink(_display_url(item.url), item.url)
    if sub:
        body.paragraph(sub, ppr="<w:keepNext/>" if item.bullets else "")
    for bullet in item.bullets:
        if bullet.text.strip():
            body.paragraph(
                body.run(bullet.text),
                style="ListBullet",
                ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>',
            )


def _document_xml(document: ResumeDocument, *, font_size_pt: float, margin_in: float) -> tuple[str, list[str]]:
    page_w, page_h = _DOCX_PAGE.get(document.page_size, _DOCX_PAGE["A4"])
    margin = round(margin_in * 1440)
    body = _Body(font_size_pt, page_w - 2 * margin)
    contact = document.contact
    if contact.name:
        body.paragraph(body.run(contact.name), style="Title")
    pieces: list[str] = []
    if contact.email:
        pieces.append(body.hyperlink(contact.email, f"mailto:{contact.email}"))
    for value in (contact.phone, contact.location):
        if value:
            pieces.append(body.run(value))
    for link in contact.links:
        pieces.append(body.hyperlink(_display_url(link.url), link.url))
    if pieces:
        body.paragraph(body.run(CONTACT_SEPARATOR).join(pieces), ppr='<w:jc w:val="center"/>')
    if document.summary and document.summary.text.strip():
        body.paragraph(body.run(SECTION_TITLES["summary"].upper()), style="Heading1")
        body.paragraph(body.run(document.summary.text))
    for section in document.sections:
        items = [i for i in section.items if i.tags or i.bullets or i.heading]
        if not items:
            continue
        body.paragraph(body.run(section.title.upper()), style="Heading1")
        for item in items:
            _item(body, item, section.key)
    return _wrap_body(body, page_w, page_h, margin), body.links


def _wrap_body(body: _Body, page_w: int, page_h: int, margin: int) -> str:
    sect = (
        f'<w:sectPr><w:pgSz w:w="{page_w}" w:h="{page_h}"/>'
        f'<w:pgMar w:top="{margin}" w:right="{margin}" w:bottom="{margin}" w:left="{margin}" '
        'w:header="0" w:footer="0" w:gutter="0"/><w:cols w:space="720"/></w:sectPr>'
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:body>{"".join(body.parts)}{sect}</w:body></w:document>'
    )
    return xml


def _styles_xml(font_size_pt: float) -> str:
    size = _half_points(font_size_pt)
    fonts = f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:cs="{FONT}" w:eastAsia="{FONT}"/>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:styles xmlns:w="{W_NS}">'
        f'<w:docDefaults><w:rPrDefault><w:rPr>{fonts}<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        '<w:lang w:val="en-US"/></w:rPr></w:rPrDefault>'
        '<w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault>'
        "</w:docDefaults>"
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:jc w:val="center"/></w:pPr>'
        f'<w:rPr><w:b/><w:bCs/><w:sz w:val="{_half_points(NAME_PT)}"/><w:szCs w:val="{_half_points(NAME_PT)}"/>'
        "</w:rPr></w:style>"
        '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="160" w:after="60"/>'
        '<w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="595959"/></w:pBdr>'
        '<w:outlineLvl w:val="0"/></w:pPr>'
        f'<w:rPr><w:b/><w:bCs/><w:caps/><w:sz w:val="{_half_points(HEADING_PT)}"/>'
        f'<w:szCs w:val="{_half_points(HEADING_PT)}"/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
        '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="80"/>'
        '<w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:bCs/></w:rPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/>'
        '<w:basedOn w:val="Normal"/><w:pPr><w:numPr><w:numId w:val="1"/></w:numPr>'
        '<w:ind w:left="280" w:hanging="200"/></w:pPr></w:style>'
        '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/>'
        '<w:rPr><w:color w:val="1F4E79"/><w:u w:val="single"/></w:rPr></w:style>'
        "</w:styles>"
    )


def _numbering_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<w:numbering xmlns:w="{W_NS}"><w:abstractNum w:abstractNumId="0">'
        '<w:multiLevelType w:val="singleLevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/>'
        '<w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="280" w:hanging="200"/></w:pPr>'
        f'<w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}"/></w:rPr></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    )


def _rels(entries: list[tuple[str, str, str, bool]]) -> str:
    rows = "".join(
        f"<Relationship Id={quoteattr(rid)} Type={quoteattr(kind)} Target={quoteattr(target)}"
        + (' TargetMode="External"' if external else "")
        + "/>"
        for rid, kind, target, external in entries
    )
    header = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    return f'{header}<Relationships xmlns="{REL_NS}">{rows}</Relationships>'


_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/numbering.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
    '<Override PartName="/docProps/core.xml" '
    'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    "</Types>"
)


def _core_xml(title: str, author: str | None) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_t(title)}</dc:title><dc:creator>{_t(author or 'CareerPilot')}</dc:creator>"
        "<cp:lastModifiedBy>CareerPilot</cp:lastModifiedBy></cp:coreProperties>"
    )


def render_docx(
    document: ResumeDocument, *, font_size_pt: float, margin_in: float, title: str = "Resume", author: str | None = None
) -> bytes:
    if document.page_size not in PAGE_SIZES_PT:
        raise ValueError("Unknown page size.")
    body, links = _document_xml(document, font_size_pt=font_size_pt, margin_in=margin_in)
    return _package(body, links, font_size_pt=font_size_pt, title=title, author=author)


def letter_docx(
    lines: list[str],
    *,
    page_size: str,
    font_size_pt: float,
    margin_in: float,
    title: str,
    author: str | None = None,
) -> bytes:
    """One paragraph per line of plain text."""
    page_w, page_h = _DOCX_PAGE.get(page_size, _DOCX_PAGE["A4"])
    margin = round(margin_in * 1440)
    body = _Body(font_size_pt, page_w - 2 * margin)
    for line in lines:
        body.paragraph(body.run(line) if line else "")
    return _package(_wrap_body(body, page_w, page_h, margin), [], font_size_pt=font_size_pt, title=title, author=author)


def _package(body: str, links: list[str], *, font_size_pt: float, title: str, author: str | None) -> bytes:
    doc_rels = [
        (
            "rIdStyles",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles",
            "styles.xml",
            False,
        ),
        (
            "rIdNumbering",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering",
            "numbering.xml",
            False,
        ),
        *((f"rIdLink{n}", HYPERLINK_REL, url, True) for n, url in enumerate(links, start=1)),
    ]
    package_rels = [
        (
            "rIdDocument",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
            "word/document.xml",
            False,
        ),
        (
            "rIdCore",
            "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
            "docProps/core.xml",
            False,
        ),
    ]
    parts = [
        ("[Content_Types].xml", _CONTENT_TYPES),
        ("_rels/.rels", _rels(package_rels)),
        ("word/document.xml", body),
        ("word/styles.xml", _styles_xml(font_size_pt)),
        ("word/numbering.xml", _numbering_xml()),
        ("word/_rels/document.xml.rels", _rels(doc_rels)),
        ("docProps/core.xml", _core_xml(title, author)),
    ]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, xml in parts:
            info = zipfile.ZipInfo(name, date_time=_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, xml.encode("utf-8"))
    return buffer.getvalue()
