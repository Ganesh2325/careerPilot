"""Contract every job source adapter implements. See docs/AGENT_ARCHITECTURE.md section 6."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from connectors.http import HttpClientError

BOARD_TOKEN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class SourceType(StrEnum):
    ATS_PUBLIC_BOARD = "ats_public_board"
    OFFICIAL_API = "official_api"
    RSS = "rss"
    USER_URL = "user_url"
    MANUAL = "manual"
    PARTNER = "partner"
    MOCK = "mock"


class PermissionStatus(StrEnum):
    PERMITTED = "permitted"
    PERMITTED_WITH_CONDITIONS = "permitted_with_conditions"
    PENDING_REVIEW = "pending_review"
    NOT_PERMITTED = "not_permitted"


ENABLEABLE_STATUSES = frozenset({PermissionStatus.PERMITTED, PermissionStatus.PERMITTED_WITH_CONDITIONS})


@dataclass(frozen=True)
class SourceMetadata:
    key: str
    name: str
    source_type: SourceType
    permission_status: PermissionStatus
    access_method: str
    docs_url: str | None
    terms_url: str | None
    terms_reviewed_at: date | None
    rate_limit_per_minute: int
    requires_board_token: bool = False
    is_mock: bool = False
    supports_search: bool = True
    setup_hint: str | None = None  # shown when the source needs something from the person running the app

    @property
    def enableable(self) -> bool:
        return self.permission_status in ENABLEABLE_STATUSES

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["source_type"] = self.source_type.value
        data["permission_status"] = self.permission_status.value
        data["terms_reviewed_at"] = self.terms_reviewed_at.isoformat() if self.terms_reviewed_at else None
        return data


@dataclass
class NormalizedJob:
    """One posting as a source describes it, before CareerPilot normalization and deduplication."""

    source_key: str
    external_id: str
    title: str
    company_name: str
    location_text: str = ""
    description_html_or_text: str = ""
    apply_url: str = ""
    source_url: str = ""
    posted_at: datetime | None = None  # None when the source does not state it; never the discovery time
    employment_type: str | None = None
    raw_compensation_text: str | None = None
    is_remote: bool | None = None
    work_mode_hint: str | None = None  # "remote" | "hybrid" | "onsite" when the source states it
    raw: dict[str, Any] = field(default_factory=dict, repr=False)  # only for payload hashing; never stored


@dataclass(frozen=True)
class SourceQuery:
    keywords: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    board_token: str | None = None
    freshness_days: int | None = None
    company_name: str | None = None  # display name for boards whose API does not return one
    countries: tuple[str, ...] = ()  # set when `locations` only expands countries; filtering uses these


@dataclass
class SourcePage:
    jobs: list[NormalizedJob]
    next_cursor: str | None = None


@dataclass(frozen=True)
class RateLimit:
    per_minute: int


class HealthState(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class HealthStatus:
    state: HealthState
    message: str = ""


class JobState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class JobValidation:
    state: JobState
    message: str = ""


class SourceError(Exception):
    """A classified adapter failure. ``code`` and ``message`` are safe to store and show."""

    default_code = "source_error"
    default_retryable = False

    def __init__(self, message: str, *, code: str | None = None, retryable: bool | None = None) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.message = message
        self.retryable = self.default_retryable if retryable is None else retryable


class SourceUnavailable(SourceError):
    default_code = "source_unavailable"
    default_retryable = True


class SourceRateLimited(SourceError):
    default_code = "rate_limited"
    default_retryable = True


class SourceNotFound(SourceError):
    default_code = "not_found"


class SourceResponseInvalid(SourceError):
    default_code = "invalid_response"


def source_error_from_http(exc: HttpClientError, *, source_name: str) -> SourceError:
    """Map a transport failure to the adapter error taxonomy."""
    if exc.code == "http_error" and exc.status == 404:
        return SourceNotFound(f"{source_name} has no such board or posting.")
    if exc.code == "http_error" and exc.status == 410:
        return SourceNotFound(f"{source_name} reports the posting is gone.", code="gone")
    if exc.code == "http_error" and exc.status == 429:
        return SourceRateLimited(f"{source_name} asked us to slow down.")
    if exc.code == "http_error" and exc.status is not None and exc.status >= 500:
        return SourceUnavailable(f"{source_name} returned a server error (HTTP {exc.status}).")
    if exc.code == "http_error":
        return SourceResponseInvalid(f"{source_name} answered with HTTP {exc.status}.")
    if exc.code == "invalid_json":
        return SourceResponseInvalid(f"{source_name} returned data that could not be read.")
    if exc.code in {"unsafe_url", "https_required"}:
        return SourceError(exc.message, code="unsafe_url")
    if exc.code == "response_too_large":
        return SourceResponseInvalid(f"{source_name} returned more data than allowed.", code="response_too_large")
    return SourceUnavailable(f"{source_name} could not be reached: {exc.message}", retryable=exc.retryable)


def as_str(value: Any) -> str:
    """A JSON value as a stripped string; anything that is not a string becomes ""."""
    return value.strip() if isinstance(value, str) else ""


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse_iso_datetime(value: Any) -> datetime | None:
    """ISO 8601 string to an aware datetime (UTC when no offset is given). None for missing or invalid."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.combine(date.fromisoformat(text[:10]), datetime.min.time())
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def require_board_token(query: SourceQuery, *, source_name: str) -> str:
    token = (query.board_token or "").strip()
    if not BOARD_TOKEN_RE.fullmatch(token):
        raise SourceError(f"{source_name} needs a valid board token.", code="board_token_required")
    return token


class JobSourceAdapter(ABC):
    """One permitted way to obtain job postings. Implementations hold no Django or database code."""

    @abstractmethod
    def get_source_metadata(self) -> SourceMetadata: ...

    @property
    def key(self) -> str:
        return self.get_source_metadata().key

    @abstractmethod
    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage: ...

    @abstractmethod
    def get_job_details(self, external_id: str) -> NormalizedJob: ...

    @abstractmethod
    def validate_job(self, job: NormalizedJob) -> JobValidation:
        """Is the posting still open and reachable? Raises SourceError when the source cannot be asked."""

    def get_rate_limit(self) -> RateLimit:
        return RateLimit(per_minute=self.get_source_metadata().rate_limit_per_minute)

    def health_check(self) -> HealthStatus:
        meta = self.get_source_metadata()
        if meta.requires_board_token:
            return HealthStatus(HealthState.UNKNOWN, "Checked per board when a search runs.")
        return HealthStatus(HealthState.OK)
