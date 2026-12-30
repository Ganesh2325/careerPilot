"""Turn source data into the fields CareerPilot stores. Pure Python; no Django imports.

Rules: raw HTML is never stored (``html_to_text``); salary and experience are recorded only
when the posting states them; nothing is inferred from the company or title alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

from common.skills import find_skills_in_text, unique_skill_names

MAX_DESCRIPTION_CHARS = 50_000
MAX_SKILLS = 50

_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "tr",
        "table",
        "section",
        "article",
        "header",
        "footer",
        "blockquote",
        "pre",
        "hr",
        "dd",
        "dt",
    }
)
_DROP_TAGS = frozenset({"script", "style", "noscript", "template", "iframe", "svg", "head", "object", "embed"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._drop_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _DROP_TAGS:
            self._drop_depth += 1
            return
        if self._drop_depth:
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _BLOCK_TAGS and not self._drop_depth:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _DROP_TAGS:
            self._drop_depth = max(0, self._drop_depth - 1)
            return
        if not self._drop_depth and tag in _BLOCK_TAGS and tag != "li":
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._drop_depth:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    """Plain text from HTML or text: scripts and styles removed, entities decoded, line breaks kept."""
    if not markup:
        return ""
    parser = _TextExtractor()
    parser.feed(markup)
    parser.close()
    lines = [re.sub(r"[ \t\r\f\v\u00a0]+", " ", line).strip() for line in "".join(parser.parts).split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text[:MAX_DESCRIPTION_CHARS]


# Work mode ---------------------------------------------------------------------------------

_HINTS = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite", "office": "onsite"}
_HYBRID = re.compile(r"\bhybrid\b", re.IGNORECASE)
_REMOTE_SHORT = re.compile(r"\b(?:remote|work from home|wfh|telecommute)\b", re.IGNORECASE)
_NOT_REMOTE = re.compile(r"\b(?:not|no|non)[- ]remote\b", re.IGNORECASE)
_ONSITE_SHORT = re.compile(r"\b(?:on-?site|in[- ]office|work from office)\b", re.IGNORECASE)
_REMOTE_BODY = re.compile(
    r"\b(?:fully remote|100% remote|remote[- ]first|remote role|remote position|work from home)\b", re.IGNORECASE
)
_HYBRID_BODY = re.compile(r"\bhybrid (?:role|position|work|model|setup|schedule)\b", re.IGNORECASE)
_ONSITE_BODY = re.compile(r"\b(?:on-?site role|on-?site position|work from office|in-office role)\b", re.IGNORECASE)


def detect_work_mode(title: str, location: str, text: str, hint: str | None = None) -> str:
    """remote, hybrid, onsite, or unknown. A source-stated value wins; then title and location; then
    explicit phrases in the description."""
    if hint and hint.lower() in _HINTS:
        return _HINTS[hint.lower()]
    short = f"{title} {location}"
    if _HYBRID.search(short):
        return "hybrid"
    if _REMOTE_SHORT.search(short) and not _NOT_REMOTE.search(short):
        return "remote"
    if _ONSITE_SHORT.search(short):
        return "onsite"
    if _HYBRID_BODY.search(text):
        return "hybrid"
    if _REMOTE_BODY.search(text) and not _NOT_REMOTE.search(text):
        return "remote"
    if _ONSITE_BODY.search(text):
        return "onsite"
    return "unknown"


# Experience --------------------------------------------------------------------------------

_YEARS = r"(?:years?|yrs?)"
_EXP_RANGE = re.compile(rf"(?<![\d.])(\d{{1,2}})\s*(?:-|–|—|to)\s*(\d{{1,2}})\s*\+?\s*{_YEARS}", re.IGNORECASE)
_EXP_PLUS = re.compile(rf"(?<![\d.])(\d{{1,2}})\s*\+\s*{_YEARS}", re.IGNORECASE)
_EXP_MIN = re.compile(rf"\b(?:minimum|min\.?|at\s+least)\s+(?:of\s+)?(\d{{1,2}})\s*{_YEARS}", re.IGNORECASE)
_EXP_PLAIN = re.compile(rf"(?<![\d.])(\d{{1,2}})\s*{_YEARS}\s+(?:of\s+)?(?:[\w-]+\s+){{0,3}}?experience", re.IGNORECASE)
_EXP_FRESHER = re.compile(
    r"\b(?:freshers?|entry[- ]level|new\s+grad(?:uate)?s?|no\s+(?:prior\s+)?experience\s+required)\b", re.IGNORECASE
)
MAX_EXPERIENCE_YEARS = 40


def _snippet(text: str, start: int, end: int) -> str:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    line = text[line_start : line_end if line_end != -1 else len(text)].strip()
    return line.lstrip("-•* ").strip()[:200]


def parse_experience(text: str) -> tuple[int | None, int | None, str | None]:
    """(min_years, max_years, snippet) as stated in the text, or (None, None, None)."""
    found: list[tuple[int, int, int | None, int | None]] = []
    for match in _EXP_RANGE.finditer(text):
        low, high = int(match[1]), int(match[2])
        if low <= high <= MAX_EXPERIENCE_YEARS:
            found.append((match.start(), match.end(), low, high))
    for pattern in (_EXP_PLUS, _EXP_MIN, _EXP_PLAIN):
        for match in pattern.finditer(text):
            if int(match[1]) <= MAX_EXPERIENCE_YEARS:
                found.append((match.start(), match.end(), int(match[1]), None))
    if found:
        start, end, min_years, max_years = min(found, key=lambda f: (f[0], -(f[1] - f[0])))
        return min_years, max_years, _snippet(text, start, end)
    if fresher := _EXP_FRESHER.search(text):
        return 0, None, _snippet(text, fresher.start(), fresher.end())
    return None, None, None


# Salary ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Salary:
    min: int | None
    max: int | None
    currency: str | None
    period: str | None  # "year" | "month" | "hour" | None when not stated
    text: str


_CURRENCIES = {"₹": "INR", "inr": "INR", "rs": "INR", "rs.": "INR", "$": "USD", "usd": "USD", "us$": "USD"}
_CURRENCIES |= {"€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}
_CUR = r"₹|INR|Rs\.?|US\$|\$|USD|€|EUR|£|GBP"
_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNIT = r"lpa|lakhs?|lacs?|k|l(?![a-z])"
_SAL_RANGE = re.compile(
    rf"(?P<cur>{_CUR})\s?(?P<a>{_NUM})\s*(?P<au>{_UNIT})?(?![a-z])\s*(?:-|–|—|to)\s*(?:{_CUR})?\s?"
    rf"(?P<b>{_NUM})\s*(?P<bu>{_UNIT})?(?![a-z])",
    re.IGNORECASE,
)
_SAL_SINGLE = re.compile(rf"(?P<cur>{_CUR})\s?(?P<a>{_NUM})\s*(?P<au>{_UNIT})?(?![a-z])", re.IGNORECASE)
_LPA_RANGE = re.compile(
    rf"(?<![\d.,])(?P<a>{_NUM})\s*(?:-|–|—|to)\s*(?P<b>{_NUM})\s*(?P<bu>lpa|lakhs?|lacs?)(?![a-z])", re.IGNORECASE
)
_LPA_SINGLE = re.compile(rf"(?<![\d.,])(?P<a>{_NUM})\s*(?P<au>lpa)(?![a-z])", re.IGNORECASE)
_PERIOD = re.compile(
    r"^\s*(?:(?:/|per|a|an)\s*)?(?P<p>year|yr|annum|month|mo|hour|hr)\b|^\s*(?P<p2>annually|p\.?\s?a\.?|monthly|hourly)",
    re.IGNORECASE,
)
_PERIOD_WORDS = {"year": "year", "yr": "year", "annum": "year", "annually": "year", "month": "month", "mo": "month"}
_PERIOD_WORDS |= {"monthly": "month", "hour": "hour", "hr": "hour", "hourly": "hour"}


def _multiplier(unit: str | None) -> float:
    if not unit:
        return 1.0
    unit = unit.lower()
    if unit == "k":
        return 1_000.0
    return 100_000.0  # lpa, lakh, lac, l


def _period_after(text: str, end: int) -> tuple[str | None, int]:
    """Pay period stated right after an amount, and where that statement ends."""
    match = _PERIOD.match(text[end : end + 30])
    if not match:
        return None, end
    word = (match["p"] or match["p2"] or "").lower().replace(" ", "").replace(".", "")
    return ("year" if word == "pa" else _PERIOD_WORDS.get(word)), end + match.end()


def parse_salary(text: str) -> Salary | None:
    """Salary only when the text states an amount with a currency (or LPA/lakh). Never estimated."""
    if not text:
        return None
    candidates: list[re.Match[str]] = []
    for pattern in (_SAL_RANGE, _LPA_RANGE, _SAL_SINGLE, _LPA_SINGLE):
        candidates.extend(pattern.finditer(text))
    if not candidates:
        return None
    match = min(candidates, key=lambda m: (m.start(), -(m.end() - m.start())))
    groups = match.groupdict()
    a_unit, b_unit = groups.get("au"), groups.get("bu")
    indian_unit = any(u and u.lower() != "k" for u in (a_unit, b_unit))
    currency = _CURRENCIES.get((groups.get("cur") or "").lower(), "INR" if indian_unit else None)
    if currency is None:
        return None
    low = float(groups["a"].replace(",", "")) * _multiplier(a_unit or b_unit)
    high_raw = groups.get("b")
    high = float(high_raw.replace(",", "")) * _multiplier(b_unit or a_unit) if high_raw else low
    low, high = min(low, high), max(low, high)
    period, end = _period_after(text, match.end())
    if any(u and u.lower() == "lpa" for u in (a_unit, b_unit)):
        period = "year"
    if period != "hour" and high < 1_000:
        return None  # "$5 million", "Rs 10 crore": amounts we cannot read reliably
    return Salary(
        min=int(low),
        max=int(high),
        currency=currency,
        period=period,
        text=text[match.start() : end].strip()[:200],
    )


def extract_skills(text: str) -> list[str]:
    return unique_skill_names(find_skills_in_text(text))[:MAX_SKILLS]
