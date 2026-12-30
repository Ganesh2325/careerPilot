"""Parsing and validation of dates and date ranges as written in resumes.

Supported forms: "Jan 2023", "January 2023", "Sept. 2021", "01/2023", "2023-01", "2023",
and ranges joined by "-", "–", "—", "to", "until", "till", with "Present", "Current",
"Now", "Ongoing", "Till date", or "To date" as an open end.
"""

from __future__ import annotations

import re
from datetime import date

from .types import DateRange, Issue, PartialDate, Severity

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip

_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_YEAR = r"(?:19[5-9]\d|20\d{2})"
_DATE = rf"(?:{_MONTH}\s*'?,?\s*{_YEAR}|(?:0?[1-9]|1[0-2])\s*/\s*{_YEAR}|{_YEAR}\s*-\s*(?:0[1-9]|1[0-2])(?!\d)|{_YEAR})"
_OPEN_END = r"(?:present|current(?:ly)?|now|ongoing|till\s+date|to\s+date|date)"
_SEP = r"\s*(?:-|–|—|to|until|till)\s*"

RANGE_RE = re.compile(rf"(?<![\w/])({_DATE}){_SEP}({_DATE}|{_OPEN_END})(?![\w/])", re.IGNORECASE)
SINGLE_DATE_RE = re.compile(rf"(?<![\w/])({_DATE})(?![\w/])", re.IGNORECASE)


def _numeric(year: int, month: int) -> PartialDate | None:
    return PartialDate(year, month) if 1 <= month <= 12 else None


def parse_date(raw: str) -> PartialDate | None:
    text = raw.strip().lower().replace("'", "").replace(",", " ")
    match = re.fullmatch(rf"({_MONTH})\s*({_YEAR})", text)
    if match:
        return PartialDate(int(match.group(2)), _MONTHS[match.group(1)[:3]])
    match = re.fullmatch(rf"(\d{{1,2}})\s*/\s*({_YEAR})", text)
    if match:
        return _numeric(int(match.group(2)), int(match.group(1)))
    match = re.fullmatch(rf"({_YEAR})\s*-\s*(\d{{2}})", text)
    if match:
        return _numeric(int(match.group(1)), int(match.group(2)))
    match = re.fullmatch(_YEAR, text)
    if match:
        return PartialDate(int(text))
    return None


def find_date_range(text: str) -> tuple[DateRange, tuple[int, int]] | None:
    """Find the first date range in text. Returns the range and its character span."""
    match = RANGE_RE.search(text)
    if match:
        start = parse_date(match.group(1))
        end_raw = match.group(2)
        is_current = re.fullmatch(_OPEN_END, end_raw.strip(), re.IGNORECASE) is not None
        end = None if is_current else parse_date(end_raw)
        return DateRange(raw=match.group(0).strip(), start=start, end=end, is_current=is_current), match.span()
    single = SINGLE_DATE_RE.search(text)
    if single:
        parsed = parse_date(single.group(1))
        # A lone date usually marks completion (graduation, certification, short project).
        return DateRange(raw=single.group(0).strip(), start=None, end=parsed), single.span()
    return None


def validate_range(dates: DateRange, *, today: date, allow_future_end: bool) -> list[Issue]:
    issues: list[Issue] = []
    now = PartialDate(today.year, today.month)
    if dates.start and dates.end and dates.end.ordinal(end=True) < dates.start.ordinal():
        issues.append(Issue("end_before_start", f"End date is before start date in '{dates.raw}'.", Severity.ERROR))
    if dates.start and dates.start.ordinal() > now.ordinal():
        issues.append(Issue("start_in_future", f"Start date in '{dates.raw}' is in the future."))
    if dates.end and dates.end.ordinal() > now.ordinal(end=True):
        if allow_future_end:
            issues.append(Issue("expected_date", f"'{dates.raw}' is an expected future date.", Severity.INFO))
        else:
            issues.append(Issue("end_in_future", f"End date in '{dates.raw}' is in the future."))
    return issues


def duration_months(dates: DateRange, *, today: date) -> int | None:
    """Inclusive month count, or None when the range cannot be measured."""
    if dates.start is None:
        return None
    if dates.is_current:
        end_ordinal = PartialDate(today.year, today.month).ordinal()
    elif dates.end is not None:
        end_ordinal = dates.end.ordinal(end=True)
    else:
        return None
    months = end_ordinal - dates.start.ordinal() + 1
    return months if months > 0 else None
