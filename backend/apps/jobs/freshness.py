"""Posting freshness. Pure Python; no Django imports.

Four different times are tracked for each listing and never substituted for one another:

- ``posted_at``: when the employer published the job, only if the source states it (nullable).
- ``first_discovered_at``: when CareerPilot first saw it.
- ``last_verified_at``: when a source last confirmed it is open.
- ``last_accessed_at``: when we last tried to reach the source, successful or not.

An unknown posting date is reported as ``unknown_posting_date`` and is never treated as new.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TypedDict

from ai.matching.preferences import calendar_age_days

NEW_MAX_DAYS = 3
RECENT_MAX_DAYS = 14
STALE_AFTER = timedelta(days=7)
REPOST_MIN_GAP = timedelta(days=1)


class FreshnessStatus(StrEnum):
    NEW = "new"
    RECENT = "recent"
    OLDER = "older"
    UNKNOWN_POSTING_DATE = "unknown_posting_date"


class Freshness(TypedDict):
    status: str
    age_days: int | None
    is_stale: bool


def age_in_days(posted_at: datetime | None, now: datetime) -> int | None:
    if posted_at is None:
        return None
    return max(0, (now - posted_at).days)


def is_stale(last_verified_at: datetime | None, now: datetime) -> bool:
    """True when the last successful check is more than 7 days old. Never-verified is not stale."""
    return last_verified_at is not None and now - last_verified_at > STALE_AFTER


def assess(posted_at: datetime | None, last_verified_at: datetime | None, now: datetime) -> Freshness:
    age = age_in_days(posted_at, now)
    if age is None:
        status = FreshnessStatus.UNKNOWN_POSTING_DATE
    elif age <= NEW_MAX_DAYS:
        status = FreshnessStatus.NEW
    elif age <= RECENT_MAX_DAYS:
        status = FreshnessStatus.RECENT
    else:
        status = FreshnessStatus.OLDER
    return {"status": status.value, "age_days": age, "is_stale": is_stale(last_verified_at, now)}


def within_days(posted_at: datetime | None, days: int, now: datetime | None = None) -> bool:
    """Calendar age of at most ``days`` UTC days. False when the posting date is unknown."""
    if posted_at is None:
        return False
    return calendar_age_days(posted_at, (now or datetime.now(tz=UTC)).astimezone(UTC).date()) <= days


def is_repost(known_posted_at: datetime | None, incoming_posted_at: datetime | None) -> bool:
    """Same job (same fingerprint) seen again with a later posting date: the employer reposted it."""
    if known_posted_at is None or incoming_posted_at is None:
        return False
    return incoming_posted_at - known_posted_at >= REPOST_MIN_GAP
