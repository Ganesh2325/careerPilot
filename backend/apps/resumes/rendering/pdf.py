"""PDF 1.4 writer for a ``Layout`` (standard library only).

Text uses the standard Type 1 fonts Helvetica and Helvetica-Bold with WinAnsiEncoding, so no font is
embedded and every line is real, selectable text drawn with ``Tj`` (readable by applicant tracking
systems and by ``pypdf``). URLs get link annotations. Content streams are Flate-compressed. The file
has a document information dictionary (Title, Producer "CareerPilot") and a byte-exact xref table.
"""

from __future__ import annotations

import zlib
from urllib.parse import quote

from .layout import DrawOp, Layout
from .metrics import PDF_FONT_NAMES

PRODUCER = "CareerPilot"
_FONT_RESOURCE = {"regular": "F1", "bold": "F2"}


def _num(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text if text not in ("-0", "") else "0"


def pdf_string(text: str) -> str:
    """A literal string in WinAnsi bytes; non-ASCII bytes as octal escapes so the stream stays ASCII."""
    out = []
    for byte in text.encode("cp1252", errors="replace"):
        if byte in (0x5C, 0x28, 0x29):  # backslash and parentheses
            out.append("\\" + chr(byte))
        elif 32 <= byte < 127:
            out.append(chr(byte))
        else:
            out.append(f"\\{byte:03o}")
    return "(" + "".join(out) + ")"


def _text_string(text: str) -> str:
    """A PDF text string (UTF-16BE with BOM, hex) for the info dictionary."""
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def _uri(url: str) -> str:
    safe = quote(url, safe=":/?#[]@!$&'*+,;=%~-._")
    return "(" + safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def _content(ops: list[DrawOp]) -> bytes:
    lines: list[str] = []
    for op in ops:
        if op.kind == "text":
            font = _FONT_RESOURCE[op.font]
            lines.append(
                f"BT /{font} {_num(op.size)} Tf 1 0 0 1 {_num(op.x)} {_num(op.y)} Tm {pdf_string(op.text)} Tj ET"
            )
        elif op.kind == "rule":
            lines.append(f"0.35 G {_num(op.size or 0.5)} w {_num(op.x)} {_num(op.y)} m {_num(op.x2)} {_num(op.y2)} l S")
    return "\n".join(lines).encode("ascii")


def render_pdf(layout: Layout, *, title: str = "Resume", author: str | None = None) -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # filled once the page tree number is known
    pages_obj = add(b"")
    f1 = add(
        f"<< /Type /Font /Subtype /Type1 /BaseFont /{PDF_FONT_NAMES['regular']} /Encoding /WinAnsiEncoding >>".encode()
    )
    f2 = add(
        f"<< /Type /Font /Subtype /Type1 /BaseFont /{PDF_FONT_NAMES['bold']} /Encoding /WinAnsiEncoding >>".encode()
    )
    info_parts = [f"/Title {_text_string(title)}", f"/Producer ({PRODUCER})", f"/Creator ({PRODUCER})"]
    if author:
        info_parts.append(f"/Author {_text_string(author)}")
    info = add(("<< " + " ".join(info_parts) + " >>").encode())

    page_numbers: list[int] = []
    width, height = _num(layout.page_width), _num(layout.page_height)
    for ops in layout.pages:
        stream = zlib.compress(_content(ops), 9)
        content = add(f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode() + stream + b"\nendstream")
        annots = []
        for op in ops:
            if op.kind == "link" and op.url:
                rect = f"[{_num(op.x)} {_num(op.y)} {_num(op.x2)} {_num(op.y2)}]"
                action = f"<< /S /URI /URI {_uri(op.url)} >>"
                annots.append(
                    add(f"<< /Type /Annot /Subtype /Link /Rect {rect} /Border [0 0 0] /A {action} >>".encode())
                )
        annot_ref = f" /Annots [{' '.join(f'{n} 0 R' for n in annots)}]" if annots else ""
        page = add(
            (
                f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 {width} {height}] /Contents {content} 0 R "
                f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> /ProcSet [/PDF /Text] >>{annot_ref} >>"
            ).encode()
        )
        page_numbers.append(page)
    kids = " ".join(f"{n} 0 R" for n in page_numbers)
    objects[pages_obj - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_numbers)} >>".encode()
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode()
    return bytes(out)
