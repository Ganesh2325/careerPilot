from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from apps.jobs.freshness import assess, is_repost, is_stale, within_days

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)


@pytest.mark.parametrize(
    ("days_ago", "status"),
    [(0, "new"), (3, "new"), (4, "recent"), (14, "recent"), (15, "older"), (200, "older")],
)
def test_status_by_age(days_ago: int, status: str) -> None:
    result = assess(NOW - timedelta(days=days_ago), NOW, NOW)
    assert result == {"status": status, "age_days": days_ago, "is_stale": False}


def test_unknown_posting_date_is_never_new() -> None:
    # Discovered and verified just now, but the source never said when it was posted.
    assert assess(None, NOW, NOW) == {"status": "unknown_posting_date", "age_days": None, "is_stale": False}


def test_future_posting_date_counts_as_today() -> None:
    assert assess(NOW + timedelta(hours=5), NOW, NOW)["age_days"] == 0


def test_stale_after_seven_days_without_verification() -> None:
    assert is_stale(NOW - timedelta(days=7), NOW) is False
    assert is_stale(NOW - timedelta(days=7, minutes=1), NOW) is True
    assert is_stale(None, NOW) is False
    assert assess(NOW - timedelta(days=1), NOW - timedelta(days=10), NOW)["is_stale"] is True


def test_within_days_excludes_unknown_dates() -> None:
    assert within_days(NOW - timedelta(days=2), 3, NOW) is True
    assert within_days(NOW - timedelta(days=4), 3, NOW) is False
    assert within_days(None, 3, NOW) is False
    assert within_days(None, 10_000) is False


def test_repost_detection() -> None:
    first = NOW - timedelta(days=20)
    assert is_repost(first, NOW) is True
    assert is_repost(first, first + timedelta(hours=3)) is False
    assert is_repost(None, NOW) is False
    assert is_repost(first, None) is False
