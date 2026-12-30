from __future__ import annotations

from datetime import date

import pytest

from apps.resumes.extraction.dates import duration_months, find_date_range, parse_date, validate_range
from apps.resumes.extraction.types import PartialDate, Severity


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Jan 2023", PartialDate(2023, 1)),
        ("January 2023", PartialDate(2023, 1)),
        ("Sept. 2021", PartialDate(2021, 9)),
        ("Sep 2021", PartialDate(2021, 9)),
        ("June, 2020", PartialDate(2020, 6)),
        ("01/2023", PartialDate(2023, 1)),
        ("1/2023", PartialDate(2023, 1)),
        ("2023-04", PartialDate(2023, 4)),
        ("2019", PartialDate(2019)),
    ],
)
def test_parse_date(raw: str, expected: PartialDate) -> None:
    assert parse_date(raw) == expected


@pytest.mark.parametrize("raw", ["13/2023", "Smarch 2020", "1800", "next year"])
def test_parse_date_rejects_invalid(raw: str) -> None:
    assert parse_date(raw) is None


@pytest.mark.parametrize(
    ("text", "start", "end", "current"),
    [
        ("Intern  Jun 2024 – Aug 2024", PartialDate(2024, 6), PartialDate(2024, 8), False),
        ("Mar 2021 - Present", PartialDate(2021, 3), None, True),
        ("07/2017 to 02/2021", PartialDate(2017, 7), PartialDate(2021, 2), False),
        ("2021 — 2025", PartialDate(2021), PartialDate(2025), False),
        ("(Jan 2022 – Till date)", PartialDate(2022, 1), None, True),
        ("2023-01 until current", PartialDate(2023, 1), None, True),
    ],
)
def test_find_date_range(text: str, start: PartialDate, end: PartialDate | None, current: bool) -> None:
    found = find_date_range(text)
    assert found is not None
    dates, _ = found
    assert (dates.start, dates.end, dates.is_current) == (start, end, current)


def test_single_date_is_treated_as_end_date() -> None:
    found = find_date_range("Graduated May 2024")
    assert found is not None
    assert found[0].start is None
    assert found[0].end == PartialDate(2024, 5)


def test_numbers_that_are_not_years_are_ignored() -> None:
    assert find_date_range("Served 1500 users with 99.9% uptime") is None


def test_validate_flags_end_before_start() -> None:
    dates, _ = find_date_range("Aug 2024 – Jun 2024")  # type: ignore[misc]
    issues = validate_range(dates, today=date(2026, 1, 1), allow_future_end=False)
    assert [(i.code, i.severity) for i in issues] == [("end_before_start", Severity.ERROR)]


def test_validate_future_end_depends_on_context() -> None:
    dates, _ = find_date_range("2023 – 2027")  # type: ignore[misc]
    today = date(2026, 12, 30)
    assert [i.code for i in validate_range(dates, today=today, allow_future_end=True)] == ["expected_date"]
    assert [i.code for i in validate_range(dates, today=today, allow_future_end=False)] == ["end_in_future"]


def test_validate_flags_future_start() -> None:
    dates, _ = find_date_range("Mar 2027 - Present")  # type: ignore[misc]
    codes = [i.code for i in validate_range(dates, today=date(2026, 12, 30), allow_future_end=False)]
    assert codes == ["start_in_future"]


def test_duration_months_inclusive_and_open_ended() -> None:
    closed, _ = find_date_range("Jun 2024 – Aug 2024")  # type: ignore[misc]
    open_ended, _ = find_date_range("Jan 2026 – Present")  # type: ignore[misc]
    assert duration_months(closed, today=date(2026, 12, 30)) == 3
    assert duration_months(open_ended, today=date(2026, 12, 30)) == 12
