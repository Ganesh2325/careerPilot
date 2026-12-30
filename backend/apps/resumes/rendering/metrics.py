"""Character widths for the standard Type 1 fonts Helvetica and Helvetica-Bold, and WinAnsi mapping.

Widths are the Adobe Font Metrics (AFM) values in 1/1000 em, indexed by WinAnsiEncoding (Windows-1252)
byte. They cover ASCII 32-126, the Windows-1252 additions (dashes, curly quotes, bullet, ellipsis, euro)
and Latin-1 160-255. A PDF viewer uses its own copy of these fonts, so the layout engine and the
viewer agree on where every line ends.

Text outside Windows-1252 cannot be drawn with these fonts. ``to_winansi`` maps common symbols to a
close ASCII form ("→" becomes "->", accented letters lose their accent when the accented form is not
in the encoding) and replaces anything else with "?", reporting what was lost.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

Font = Literal["regular", "bold"]
PDF_FONT_NAMES: dict[Font, str] = {"regular": "Helvetica", "bold": "Helvetica-Bold"}

# fmt: off
_ASCII_REGULAR = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,  # 32-47
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,  # 48-63
    1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,  # 64-79
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,  # 80-95
    333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,  # 96-111
    556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,  # 112-126
)
_ASCII_BOLD = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278,  # 32-47
    556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333, 584, 584, 584, 611,  # 48-63
    975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,  # 64-79
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556,  # 80-95
    333, 556, 611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611,  # 96-111
    611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,  # 112-126
)
# Windows-1252 bytes 0x80-0x9F that are defined: (byte, regular, bold).
_WIN_EXTRA = (
    (0x80, 556, 556), (0x82, 222, 278), (0x83, 556, 556), (0x84, 333, 500), (0x85, 1000, 1000),
    (0x86, 556, 556), (0x87, 556, 556), (0x88, 333, 333), (0x89, 1000, 1000), (0x8A, 667, 667),
    (0x8B, 333, 333), (0x8C, 1000, 1000), (0x8E, 611, 611), (0x91, 222, 278), (0x92, 222, 278),
    (0x93, 333, 500), (0x94, 333, 500), (0x95, 350, 350), (0x96, 556, 556), (0x97, 1000, 1000),
    (0x98, 333, 333), (0x99, 1000, 1000), (0x9A, 500, 556), (0x9B, 333, 333), (0x9C, 944, 944),
    (0x9E, 500, 500), (0x9F, 667, 667),
)
_LATIN1_REGULAR = (
    278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556, 584, 333, 737, 333,  # A0-AF
    400, 584, 333, 333, 333, 556, 537, 278, 333, 333, 365, 556, 834, 834, 834, 611,  # B0-BF
    667, 667, 667, 667, 667, 667, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,  # C0-CF
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,  # D0-DF
    556, 556, 556, 556, 556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278,  # E0-EF
    556, 556, 556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,  # F0-FF
)
_LATIN1_BOLD = (
    278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556, 584, 333, 737, 333,  # A0-AF
    400, 584, 333, 333, 333, 611, 556, 278, 333, 333, 365, 556, 834, 834, 834, 611,  # B0-BF
    722, 722, 722, 722, 722, 722, 1000, 722, 667, 667, 667, 667, 278, 278, 278, 278,  # C0-CF
    722, 722, 778, 778, 778, 778, 778, 584, 778, 722, 722, 722, 722, 667, 667, 611,  # D0-DF
    556, 556, 556, 556, 556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278,  # E0-EF
    611, 611, 611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556,  # F0-FF
)
# fmt: on


def _table(ascii_widths: tuple[int, ...], latin1: tuple[int, ...], column: int) -> dict[int, int]:
    widths = {32 + i: w for i, w in enumerate(ascii_widths)}
    widths.update({entry[0]: entry[column] for entry in _WIN_EXTRA})
    widths.update({0xA0 + i: w for i, w in enumerate(latin1)})
    return widths


WIDTHS: dict[Font, dict[int, int]] = {
    "regular": _table(_ASCII_REGULAR, _LATIN1_REGULAR, 1),
    "bold": _table(_ASCII_BOLD, _LATIN1_BOLD, 2),
}
DEFAULT_WIDTH = 556

# Close ASCII (or Windows-1252) forms for common characters outside the encoding.
_SUBSTITUTES = {
    "\u2010": "-",  # hyphen
    "\u2011": "-",  # non-breaking hyphen
    "\u2012": "–",  # figure dash
    "\u2015": "—",  # horizontal bar
    "\u2212": "-",  # minus sign
    "\u2023": "•",
    "\u25cf": "•",
    "\u25aa": "•",
    "\u25e6": "•",
    "\u2043": "•",
    "\u2219": "•",
    "\u27a2": ">",
    "\u27a4": ">",
    "\u25ba": ">",
    "\u25b6": ">",
    "\u2192": "->",
    "\u2190": "<-",
    "\u2194": "<->",
    "\u21d2": "=>",
    "\u2264": "<=",
    "\u2265": ">=",
    "\u2260": "!=",
    "\u2248": "~",
    "\u2032": "'",
    "\u2033": '"',
    "\u201b": "'",
    "\u201f": '"',
    "\u00a0": " ",
    "\u2009": " ",
    "\u200a": " ",
    "\u2002": " ",
    "\u2003": " ",
    "\u202f": " ",
    "\u2713": "v",
    "\u2714": "v",
    "\u2605": "*",
    "\u2606": "*",
    "\u20b9": "Rs.",  # rupee sign
}
_DROP = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)


def encodable(ch: str) -> bool:
    try:
        ch.encode("cp1252")
    except UnicodeEncodeError:
        return False
    return True


@dataclass(frozen=True)
class WinAnsiText:
    text: str
    unsupported: tuple[str, ...] = ()  # characters replaced with "?"
    substituted: tuple[str, ...] = ()  # characters replaced with a close form


def to_winansi(text: str) -> WinAnsiText:
    """Map text to characters Helvetica can draw. Lost characters are reported, never silently dropped."""
    out: list[str] = []
    unsupported: dict[str, None] = {}
    substituted: dict[str, None] = {}
    for ch in unicodedata.normalize("NFC", text.translate(_DROP)):
        if ch in ("\n", "\t"):
            out.append(" ")
        elif ord(ch) < 32 or ord(ch) == 127:
            continue
        elif encodable(ch) and ch not in _SUBSTITUTES:
            out.append(ch)
        elif ch in _SUBSTITUTES:
            out.append(_SUBSTITUTES[ch])
            substituted.setdefault(ch, None)
        else:
            base = "".join(c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c))
            if base and all(encodable(c) for c in base):
                out.append(base)
                substituted.setdefault(ch, None)
            else:
                out.append("?")
                unsupported.setdefault(ch, None)
    return WinAnsiText("".join(out), tuple(unsupported), tuple(substituted))


def char_width(ch: str, font: Font) -> int:
    try:
        code = ch.encode("cp1252")[0]
    except (UnicodeEncodeError, IndexError):
        return DEFAULT_WIDTH
    return WIDTHS[font].get(code, DEFAULT_WIDTH)


def text_width(text: str, font: Font, size: float) -> float:
    """Width in points of already WinAnsi-mapped text."""
    return sum(char_width(ch, font) for ch in text) * size / 1000.0
