"""Job discovery: store normalized jobs, deduplicate, run searches, and record user decisions.

Every function takes the acting user and reads through ``.for_user(user)``. Celery tasks pass
IDs and the owner is re-loaded from the row.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Any

from django.db import transaction
from django.db.models import Case, Count, Exists, OuterRef, Q, QuerySet, Subquery, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status

from ai.matching.preferences import MISMATCH, country_search_terms, country_status, location_status
from apps.audit.services import record
from apps.core.background import run_in_background
from apps.core.exceptions import DomainError
from apps.preferences.models import CareerSearchProfile, CompanyPreference, CompanyPreferenceKind
from common.security.url_safety import UnsafeUrlError, validate_public_url
from connectors.job_sources.base import (
    BOARD_TOKEN_RE,
    JobState,
    NormalizedJob,
    SourceError,
    SourceNotFound,
    SourceQuery,
    SourceRateLimited,
    SourceResponseInvalid,
)
from connectors.job_sources.manual import ManualAdapter
from connectors.job_sources.registry import SourceRegistry

from . import sources
from .dedup import (
    DedupCandidate,
    DuplicateKind,
    classify_pair,
    extract_ats_id,
    normalize_company,
    normalize_location,
    normalize_title,
)
from .freshness import STALE_AFTER, is_repost, within_days
from .models import (
    DuplicateDecision,
    JobBoardSubscription,
    JobDeduplicationRecord,
    JobListing,
    JobMatch,
    JobSearchRun,
    JobSourceReference,
    ListingStatus,
    SearchRunStatus,
    UserState,
)
from .models import DuplicateKind as DuplicateKindChoice
from .normalize import detect_work_mode, extract_skills, html_to_text, parse_experience, parse_salary
from .rate_limit import source_bucket

logger = logging.getLogger(__name__)

ATS_PROVIDERS = frozenset({"greenhouse", "lever", "ashby"})
MAX_PAGES_PER_QUERY = 5
MAX_PROBABLE_CANDIDATES = 200


def _not_found(what: str = "Job") -> DomainError:
    return DomainError("not_found", f"{what} not found.", status_code=status.HTTP_404_NOT_FOUND)


# Reads ---------------------------------------------------------------------------------------


def _pending_duplicates(field: str) -> Exists:
    return Exists(
        JobDeduplicationRecord.objects.filter(
            **{field: OuterRef("pk")},
            decision=DuplicateDecision.PENDING,
            other_listing__isnull=False,
        )
    )


def _match_subquery(user: Any) -> QuerySet[JobMatch]:
    """Matches of the outer listing, best first: the default search profile's newest, then any newest."""
    default_profile = (
        CareerSearchProfile.objects.for_user(user).filter(is_default=True).values_list("pk", flat=True).first()
    )
    matches = JobMatch.objects.filter(owner=user, listing=OuterRef("pk"))
    if default_profile is None:
        return matches.order_by("-computed_at")
    return matches.order_by(Case(When(search_profile_id=default_profile, then=0), default=1), "-computed_at")


def latest_match(user: Any, listing: JobListing) -> JobMatch | None:
    default_profile = (
        CareerSearchProfile.objects.for_user(user).filter(is_default=True).values_list("pk", flat=True).first()
    )
    matches = JobMatch.objects.for_user(user).filter(listing=listing)
    if default_profile is not None:
        return matches.order_by(
            Case(When(search_profile_id=default_profile, then=0), default=1), "-computed_at"
        ).first()
    return matches.order_by("-computed_at").first()


def listings_for(user: Any) -> QuerySet[JobListing]:
    refs = (
        JobSourceReference.objects.filter(listing=OuterRef("pk"))
        .order_by()
        .values("listing")
        .annotate(n=Count("pk"))
        .values("n")
    )
    matches = _match_subquery(user)
    return JobListing.objects.for_user(user).annotate(
        sources_count=Coalesce(Subquery(refs), 0),
        pending_out=_pending_duplicates("listing"),
        pending_in=_pending_duplicates("other_listing"),
        match_score=Subquery(matches.values("score")[:1]),
        match_category=Subquery(matches.values("category")[:1]),
        match_computed_at=Subquery(matches.values("computed_at")[:1]),
    )


def get_listing(user: Any, listing_id: Any) -> JobListing:
    listing = listings_for(user).filter(pk=listing_id).first()
    if listing is None:
        raise _not_found()
    return listing


def probable_duplicates(user: Any, listing: JobListing) -> list[dict[str, Any]]:
    records = (
        JobDeduplicationRecord.objects.for_user(user)
        .filter(Q(listing=listing) | Q(other_listing=listing), decision=DuplicateDecision.PENDING)
        .exclude(other_listing__isnull=True)
        .select_related("listing", "other_listing")
    )
    result = []
    for rec in records:
        other = rec.other_listing if rec.listing_id == listing.pk else rec.listing
        if other is None:
            continue
        result.append(
            {
                "id": str(other.pk),
                "title": other.title,
                "company_name": other.company_name,
                "score": rec.score,
                "reasons": list(rec.reasons),
            }
        )
    return result


def excluded_company_keys(user: Any) -> set[str]:
    """Normalized names of every company the user excluded (globally or in any search profile)."""
    names = CompanyPreference.objects.for_user(user).filter(kind=CompanyPreferenceKind.EXCLUDED)
    return {normalize_company(name) for name in names.values_list("name", flat=True)}


# Normalization and upsert ------------------------------------------------------------------


class UpsertOutcome(StrEnum):
    NEW = "new"
    UPDATED = "updated"  # the same source reference was seen again
    DUPLICATE = "duplicate"  # a new source reference matched an existing listing exactly


def _safe_link(url: str) -> str:
    """Only http(s) links of a storable length reach the API; anything else (javascript:, data:) is dropped."""
    url = (url or "").strip()
    if len(url) > 2048 or not url.lower().startswith(("https://", "http://")):
        return ""
    return url


def _one_line(value: str) -> str:
    """Short source fields as plain text: tags removed, entities decoded, whitespace collapsed."""
    return " ".join(html_to_text(value or "").split())


@dataclass(frozen=True)
class PreparedJob:
    job: NormalizedJob
    fields: dict[str, Any]
    candidate: DedupCandidate
    payload_hash: str


def prepare(job: NormalizedJob) -> PreparedJob:
    description = html_to_text(job.description_html_or_text)
    salary = parse_salary(job.raw_compensation_text or "") or parse_salary(description)
    exp_min, exp_max, exp_text = parse_experience(description)
    hint = job.work_mode_hint or ("remote" if job.is_remote else None)
    apply_url, source_url = _safe_link(job.apply_url), _safe_link(job.source_url)
    title = _one_line(job.title)[:300]
    company = (_one_line(job.company_name) or "Unknown company")[:200]
    location = _one_line(job.location_text)[:300]
    skills = extract_skills(f"{title}\n{description}")
    fields: dict[str, Any] = {
        "title": title,
        "company_name": company,
        "company_key": normalize_company(company)[:200],
        "location_text": location,
        "work_mode": detect_work_mode(title, location, description, hint=hint),
        "employment_type": (job.employment_type or "").strip()[:60] or None,
        "experience_min_years": exp_min,
        "experience_max_years": exp_max,
        "experience_text": exp_text,
        "salary_min": salary.min if salary else None,
        "salary_max": salary.max if salary else None,
        "salary_currency": salary.currency if salary else None,
        "salary_period": salary.period if salary else None,
        "salary_text": salary.text if salary else None,
        "skills": skills,
        "skills_text": " | ".join(skills).lower(),
        "description_text": description,
        "description_hash": hashlib.sha256(description.encode()).hexdigest() if description else "",
        "apply_url": apply_url or source_url,
        "source_url": source_url or apply_url,
        "posted_at": job.posted_at,
    }
    candidate = DedupCandidate.build(
        source_key=job.source_key,
        external_id=job.external_id,
        url=fields["source_url"],
        alt_urls=(fields["apply_url"],),
        company_name=company,
        title=title,
        location_text=fields["location_text"],
        description_text=description,
    )
    if not candidate.ats_key and job.source_key in ATS_PROVIDERS and "/" in job.external_id:
        candidate = replace(candidate, ats_key=f"{job.source_key}:{job.external_id.split('/', 1)[1]}")
    fields["canonical_url"] = candidate.canonical_url
    fields["ats_job_key"] = candidate.ats_key
    raw = job.raw or {k: v for k, v in fields.items() if k != "skills_text"}
    payload_hash = hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()
    return PreparedJob(job=job, fields=fields, candidate=candidate, payload_hash=payload_hash)


def _find_exact(user: Any, candidate: DedupCandidate) -> tuple[JobListing | None, str]:
    listings = JobListing.objects.for_user(user)
    if candidate.canonical_url:
        found = listings.filter(canonical_url=candidate.canonical_url).first()
        if found:
            return found, "same_canonical_url"
    if candidate.ats_key:
        found = listings.filter(ats_job_key=candidate.ats_key).first()
        if found:
            return found, "same_ats_job_id"
    return None, ""


_FILLABLE = (
    "employment_type",
    "experience_min_years",
    "experience_max_years",
    "experience_text",
    "salary_min",
    "salary_max",
    "salary_currency",
    "salary_period",
    "salary_text",
    "description_text",
    "description_hash",
    "location_text",
    "apply_url",
    "source_url",
    "posted_at",
)


def _refresh(listing: JobListing, prepared: PreparedJob, *, same_source: bool, changed: bool, now: datetime) -> None:
    fields = prepared.fields
    if same_source and changed:
        # The source edited its own posting: take its current content, but keep the first posting date.
        for name, value in fields.items():
            if name not in {"posted_at", "canonical_url", "ats_job_key"}:
                setattr(listing, name, value)
    else:
        for name in _FILLABLE:
            if getattr(listing, name) in (None, "", []) and fields[name] not in (None, "", []):
                setattr(listing, name, fields[name])
        if not listing.skills and fields["skills"]:
            listing.skills, listing.skills_text = fields["skills"], fields["skills_text"]
    if is_repost(listing.posted_at, fields["posted_at"]):
        listing.last_reposted_at = fields["posted_at"]
    if listing.posted_at is None and fields["posted_at"] is not None:
        listing.posted_at = fields["posted_at"]
    listing.last_verified_at = now
    listing.last_accessed_at = now
    listing.last_access_error = ""
    if listing.status != ListingStatus.ACTIVE:
        listing.status = ListingStatus.ACTIVE
    listing.save()


def _candidate_for(listing: JobListing) -> DedupCandidate:
    return DedupCandidate(
        source_key=listing.primary_source_key,
        external_id="",
        canonical_url=listing.canonical_url,
        ats_key=listing.ats_job_key,
        company_key=listing.company_key,
        title_key=normalize_title(listing.title),
        location_key=normalize_location(listing.location_text),
        description_text=listing.description_text,
    )


def _record_probable_duplicates(user: Any, listing: JobListing, candidate: DedupCandidate) -> int:
    others = (
        JobListing.objects.for_user(user)
        .filter(company_key=listing.company_key)
        .exclude(pk=listing.pk)
        .order_by("-first_discovered_at")[:MAX_PROBABLE_CANDIDATES]
    )
    found = 0
    for other in others:
        decision = classify_pair(candidate, _candidate_for(other))
        if decision.kind != DuplicateKind.PROBABLE:
            continue
        JobDeduplicationRecord.objects.get_or_create(
            owner=user,
            listing=listing,
            other_listing=other,
            defaults={
                "kind": DuplicateKindChoice.PROBABLE,
                "score": decision.score,
                "reasons": decision.reasons,
                "decision": DuplicateDecision.PENDING,
            },
        )
        found += 1
    return found


@transaction.atomic
def upsert_job(user: Any, job: NormalizedJob, *, now: datetime | None = None) -> tuple[JobListing, UpsertOutcome]:
    """Store one source job for the user: refresh, merge into an exact duplicate, or create."""
    now = now or timezone.now()
    prepared = prepare(job)
    fetched = job.source_key != ManualAdapter().key
    ref = (
        JobSourceReference.objects.for_user(user)
        .select_related("listing")
        .filter(source_key=job.source_key, external_id=job.external_id[:300])
        .first()
    )
    if ref is not None:
        changed = ref.payload_hash != prepared.payload_hash
        ref.fetched_at, ref.payload_hash = now, prepared.payload_hash
        ref.source_url = prepared.fields["source_url"]
        ref.save(update_fields=["fetched_at", "payload_hash", "source_url", "updated_at"])
        _refresh(ref.listing, prepared, same_source=True, changed=changed, now=now)
        return ref.listing, UpsertOutcome.UPDATED

    existing, reason = _find_exact(user, prepared.candidate)
    if existing is not None:
        JobSourceReference.objects.create(
            owner=user,
            listing=existing,
            source_key=job.source_key,
            external_id=job.external_id[:300],
            source_url=prepared.fields["source_url"],
            fetched_at=now,
            payload_hash=prepared.payload_hash,
        )
        JobDeduplicationRecord.objects.create(
            owner=user,
            listing=existing,
            other_listing=None,
            kind=DuplicateKindChoice.EXACT,
            score=1.0,
            reasons=[reason, f"source:{job.source_key}"],
            decision=DuplicateDecision.AUTO_MERGED,
        )
        if fetched:
            _refresh(existing, prepared, same_source=False, changed=True, now=now)
        return existing, UpsertOutcome.DUPLICATE

    listing = JobListing.objects.create(
        owner=user,
        primary_source_key=job.source_key,
        first_discovered_at=now,
        last_verified_at=now if fetched else None,
        last_accessed_at=now if fetched else None,
        status=ListingStatus.ACTIVE if fetched else ListingStatus.UNKNOWN,
        **prepared.fields,
    )
    JobSourceReference.objects.create(
        owner=user,
        listing=listing,
        source_key=job.source_key,
        external_id=job.external_id[:300],
        source_url=prepared.fields["source_url"],
        fetched_at=now,
        payload_hash=prepared.payload_hash,
    )
    _record_probable_duplicates(user, listing, prepared.candidate)
    from apps.applications import listing as application_listing

    application_listing.adopt(user, listing)
    return listing, UpsertOutcome.NEW


# User actions ------------------------------------------------------------------------------


def create_manual(user: Any, data: dict[str, Any]) -> JobListing:
    job = ManualAdapter().build_job(
        title=data["title"],
        company_name=data["company_name"],
        description_text=data["description_text"],
        location_text=data.get("location_text") or "",
        apply_url=data.get("apply_url") or "",
        posted_at=data.get("posted_at"),
        work_mode=data.get("work_mode") if data.get("work_mode") != "unknown" else None,
    )
    listing, outcome = upsert_job(user, job)
    record("jobs.manual_created", actor=user, target=listing, merged=outcome != UpsertOutcome.NEW)
    return listing


def import_from_url(user: Any, url: str) -> tuple[JobListing, bool]:
    """Returns (listing, created). An exact match with an existing listing is returned without fetching."""
    try:
        safe = validate_public_url(url, resolver=sources.get_resolver())
    except UnsafeUrlError as exc:
        raise DomainError(
            "unsafe_url", "This link cannot be fetched.", status_code=400, details={"reason": exc.code}
        ) from exc
    ats = extract_ats_id(safe.url)
    probe = DedupCandidate.build(
        source_key="user_url",
        external_id="",
        url=safe.url,
        company_name="",
        title="",
        location_text="",
        description_text="",
    )
    existing, _ = _find_exact(user, probe)
    if existing is not None:
        record("jobs.imported_from_url", actor=user, target=existing, duplicate=True)
        return existing, False

    registry = sources.get_registry()
    try:
        adapter = registry.get("user_url")
        bucket_key = ats.provider if ats and ats.board and registry.is_enabled(ats.provider) else "user_url"
        meta = registry.get(bucket_key).get_source_metadata()
        if not source_bucket(bucket_key, meta.rate_limit_per_minute).try_acquire():
            raise SourceRateLimited("Too many requests to this source; try again in a minute.")
        job = adapter.get_job_details(safe.url)
    except (SourceNotFound, SourceResponseInvalid) as exc:
        raise DomainError("no_job_found", "No job posting was found at that link.", status_code=422) from exc
    except SourceError as exc:
        if exc.code == "unsafe_url":
            raise DomainError(
                "unsafe_url", "This link cannot be fetched.", status_code=400, details={"reason": "redirect"}
            ) from exc
        raise DomainError(
            "source_unavailable",
            "The page could not be fetched right now.",
            status_code=502,
            details={"reason": exc.code},
        ) from exc
    listing, outcome = upsert_job(user, job)
    record("jobs.imported_from_url", actor=user, target=listing, duplicate=outcome != UpsertOutcome.NEW)
    return listing, outcome == UpsertOutcome.NEW


def _set_state(user: Any, listing_id: Any, action: str, **changes: Any) -> JobListing:
    with transaction.atomic():
        listing = get_listing(user, listing_id)
        for name, value in changes.items():
            setattr(listing, name, value)
        listing.save(update_fields=[*changes, "updated_at"])
        record(action, actor=user, target=listing)
    return get_listing(user, listing_id)


def save_job(user: Any, listing_id: Any) -> JobListing:
    return _set_state(
        user,
        listing_id,
        "jobs.saved",
        user_state=UserState.SAVED,
        saved_at=timezone.now(),
        rejected_at=None,
        rejection_reason="",
    )


def unsave_job(user: Any, listing_id: Any) -> JobListing:
    listing = get_listing(user, listing_id)
    if listing.user_state != UserState.SAVED:
        return listing
    return _set_state(user, listing_id, "jobs.unsaved", user_state=UserState.DISCOVERED, saved_at=None)


def reject_job(user: Any, listing_id: Any, reason: str = "") -> JobListing:
    return _set_state(
        user,
        listing_id,
        "jobs.rejected",
        user_state=UserState.REJECTED,
        rejected_at=timezone.now(),
        rejection_reason=reason.strip()[:500],
        saved_at=None,
    )


def restore_job(user: Any, listing_id: Any) -> JobListing:
    listing = get_listing(user, listing_id)
    if listing.user_state != UserState.REJECTED:
        return listing
    return _set_state(
        user, listing_id, "jobs.restored", user_state=UserState.DISCOVERED, rejected_at=None, rejection_reason=""
    )


def verify_job(user: Any, listing_id: Any) -> JobListing:
    """Ask the source whether the job is still open. A network failure leaves the status unchanged."""
    listing = get_listing(user, listing_id)
    registry = sources.get_registry()
    now = timezone.now()
    target: tuple[str, str, str] | None = None  # (source_key, external_id, url)
    for ref in listing.source_references.all():
        if ref.source_key != "manual" and registry.is_enabled(ref.source_key):
            target = (ref.source_key, ref.external_id, ref.source_url or listing.source_url)
            break
    if target is None and listing.apply_url and registry.is_enabled("user_url"):
        target = ("user_url", listing.apply_url, listing.apply_url)
    if target is None:
        listing.last_access_error = "not_verifiable"
        listing.save(update_fields=["last_access_error", "updated_at"])
        return get_listing(user, listing_id)

    key, external_id, url = target
    adapter = registry.get(key)
    job = NormalizedJob(
        source_key=key,
        external_id=external_id,
        title=listing.title,
        company_name=listing.company_name,
        source_url=url,
        apply_url=listing.apply_url,
    )
    listing.last_accessed_at = now
    try:
        if not source_bucket(key, adapter.get_source_metadata().rate_limit_per_minute).try_acquire():
            raise SourceRateLimited("Too many requests to this source; try again in a minute.")
        result = adapter.validate_job(job)
    except SourceError as exc:
        listing.last_access_error = exc.code[:60]
        listing.save(update_fields=["last_accessed_at", "last_access_error", "updated_at"])
        record("jobs.verify_failed", actor=user, target=listing, source=key, code=exc.code)
        return get_listing(user, listing_id)

    listing.last_access_error = ""
    if result.state == JobState.OPEN:
        listing.status, listing.last_verified_at = ListingStatus.ACTIVE, now
    elif result.state == JobState.CLOSED:
        listing.status, listing.last_verified_at = ListingStatus.CLOSED, now
    listing.save()
    record("jobs.verified", actor=user, target=listing, source=key, result=result.state.value)
    return get_listing(user, listing_id)


def _merge_into(keep: JobListing, remove: JobListing) -> None:
    JobSourceReference.objects.filter(listing=remove).update(listing=keep)
    for name in _FILLABLE:
        if getattr(keep, name) in (None, "", []) and getattr(remove, name) not in (None, "", []):
            setattr(keep, name, getattr(remove, name))
    if not keep.skills and remove.skills:
        keep.skills, keep.skills_text = remove.skills, remove.skills_text
    keep.first_discovered_at = min(keep.first_discovered_at, remove.first_discovered_at)
    verified = [t for t in (keep.last_verified_at, remove.last_verified_at) if t is not None]
    keep.last_verified_at = max(verified) if verified else None
    if keep.user_state == UserState.DISCOVERED and remove.user_state == UserState.SAVED:
        keep.user_state, keep.saved_at = UserState.SAVED, remove.saved_at
    keep.save()


@transaction.atomic
def resolve_duplicate(user: Any, listing_id: Any, *, other_id: Any, decision: str) -> JobListing:
    listing = get_listing(user, listing_id)
    other = get_listing(user, other_id)
    if listing.pk == other.pk:
        raise DomainError("invalid_pair", "A job cannot be a duplicate of itself.")
    rec = (
        JobDeduplicationRecord.objects.for_user(user)
        .select_for_update()
        .filter(Q(listing=listing, other_listing=other) | Q(listing=other, other_listing=listing))
        .first()
    )
    if rec is None:
        raise DomainError("not_a_probable_duplicate", "These jobs were not flagged as possible duplicates.")
    if decision == DuplicateDecision.NOT_DUPLICATE:
        rec.decision = DuplicateDecision.NOT_DUPLICATE
        rec.save(update_fields=["decision", "updated_at"])
    else:
        from apps.applications import services as application_services

        application_services.lock_applications_for_jobs(user, (listing.pk, other.pk))
        # Keep this record (pointing at the kept listing) as the trail; drop other pending pairs of the removed one.
        JobDeduplicationRecord.objects.filter(Q(listing=other) | Q(other_listing=other)).exclude(pk=rec.pk).delete()
        rec.listing, rec.other_listing, rec.decision = listing, other, DuplicateDecision.DUPLICATE
        rec.save(update_fields=["listing", "other_listing", "decision", "updated_at"])
        _merge_into(listing, other)
        from apps.applications import listing as application_listing

        moved = application_listing.relink_merged(user, listing, other)
        other.delete()
        for application in moved:
            application_services.revalidate(application)
    record("jobs.duplicate_resolved", actor=user, target=listing, decision=decision, other=str(other_id))
    return get_listing(user, listing_id)


# Board subscriptions -----------------------------------------------------------------------


def add_board_subscription(user: Any, *, source_key: str, board_token: str, company_name: str = "") -> Any:
    registry = sources.get_registry()
    if not registry.is_enabled(source_key) or not registry.get(source_key).get_source_metadata().requires_board_token:
        raise DomainError("invalid_source", "This source is not available for board subscriptions.")
    if not BOARD_TOKEN_RE.fullmatch(board_token):
        raise DomainError("invalid_board_token", "Board tokens use letters, digits, '.', '_' and '-' only.")
    with transaction.atomic():
        existing = JobBoardSubscription.objects.for_user(user).filter(source_key=source_key, board_token=board_token)
        if existing.exists():
            raise DomainError("duplicate_subscription", "This board is already in your list.", status_code=409)
        sub = JobBoardSubscription.objects.create(
            owner=user, source_key=source_key, board_token=board_token, company_name=company_name.strip()[:200]
        )
        record("jobs.board_subscription_added", actor=user, target=sub, source=source_key)
    return sub


def delete_board_subscription(user: Any, subscription_id: Any) -> None:
    sub = JobBoardSubscription.objects.for_user(user).filter(pk=subscription_id).first()
    if sub is None:
        raise _not_found("Board subscription")
    record("jobs.board_subscription_removed", actor=user, target=sub, source=sub.source_key)
    sub.delete()


# Search runs -------------------------------------------------------------------------------


def _clean_list(values: Any, limit: int = 20) -> list[str]:
    seen: dict[str, None] = {}
    for value in values or []:
        text = str(value).strip()[:100]
        if text:
            seen.setdefault(text, None)
    return list(seen)[:limit]


def start_search(
    user: Any,
    *,
    search_profile_id: Any = None,
    keywords: list[str] | None = None,
    locations: list[str] | None = None,
    freshness_days: int | None = None,
    source_keys: list[str] | None = None,
) -> JobSearchRun:
    profiles = CareerSearchProfile.objects.for_user(user)
    profile = None
    if search_profile_id is not None:
        profile = profiles.filter(pk=search_profile_id).first()
        if profile is None:
            raise _not_found("Search profile")
    elif not keywords and not locations:
        profile = profiles.filter(is_active=True).order_by("-is_default", "name").first()

    registry = sources.get_registry()
    requested = _clean_list(source_keys)
    for key in requested:
        meta = sources.ALL_METADATA.get(key) or next(
            (e.metadata for e in registry.catalog() if e.metadata.key == key), None
        )
        if meta is None:
            raise DomainError("unknown_source", f"Unknown job source {key!r}.", details={"source": key})
        if not meta.supports_search:
            raise DomainError("source_not_searchable", f"{meta.name} cannot be searched.", details={"source": key})

    titles = [*profile.target_titles, *profile.alternative_titles] if profile else []
    if titles and profile:
        titles += profile.required_skills  # widens the title search only
    query = {
        "search_profile_id": str(profile.pk) if profile else None,
        "keywords": _clean_list(keywords) or _clean_list(titles),
        "locations": _clean_list(locations)
        or (_clean_list(profile.locations or country_search_terms(profile.countries), 40) if profile else []),
        "freshness_days": freshness_days or (profile.posting_freshness_days if profile else None),
        "sources": requested or None,
    }
    if not _clean_list(locations) and profile and not profile.locations and profile.countries:
        query["countries"] = _clean_list(profile.countries)
    with transaction.atomic():
        run = JobSearchRun.objects.create(owner=user, search_profile=profile, query=query)
        record("jobs.search_started", actor=user, target=run)
        transaction.on_commit(lambda: _enqueue_search(run.pk))
    return run


def _enqueue_search(run_id: Any) -> None:
    from .tasks import run_job_search

    run_in_background(run_job_search.delay, str(run_id))


def get_search_run(user: Any, run_id: Any) -> JobSearchRun:
    run = JobSearchRun.objects.for_user(user).filter(pk=run_id).first()
    if run is None:
        raise _not_found("Search run")
    return run


def _tokens(text: str) -> set[str]:
    title = normalize_title(text)
    title = re.sub(r"\b(back|front) end\b", r"\1end", title)
    title = re.sub(r"\bfull stack\b", "fullstack", title)
    return {"engineer" if word == "developer" else word for word in title.split()}


def matches_query(job: NormalizedJob, query: SourceQuery, now: datetime) -> bool:
    """Local filtering of board results: keyword in title, location, posting freshness."""
    if query.keywords:
        title = _tokens(job.title)
        if not any((words := _tokens(k)) and words <= title for k in query.keywords):
            return False
    if query.locations or query.countries:
        mode = detect_work_mode(job.title, job.location_text, "", hint=job.work_mode_hint)
        place = _one_line(job.location_text)
        status = (
            country_status(place, mode, query.countries)[0]
            if query.countries
            else location_status(place, mode, query.locations)
        )
        if status == MISMATCH:  # an unstated location or country is kept
            return False
    # A posting with no stated date is kept; only a stated old date excludes it.
    if query.freshness_days and job.posted_at is not None:
        return within_days(job.posted_at, query.freshness_days, now)
    return True


def _source_result(key: str, status_: str, **extra: Any) -> dict[str, Any]:
    return {
        "key": key,
        "status": status_,
        "fetched": extra.get("fetched", 0),
        "new": extra.get("new", 0),
        "duplicates": extra.get("duplicates", 0),
        "error_code": extra.get("error_code"),
        "error_message": extra.get("error_message"),
    }


def _run_source(
    user: Any,
    registry: SourceRegistry,
    key: str,
    base: SourceQuery,
    boards: list[JobBoardSubscription],
    now: datetime,
    *,
    collect: list[str] | None = None,
    max_jobs: int | None = None,
) -> tuple[dict[str, Any], int]:
    """Run one source. Never raises: failures are returned as a classified result.

    ``collect`` receives the id of every listing the source produced (new or existing); ``max_jobs``
    stops storing after that many matching jobs.
    """
    try:
        adapter = registry.get(key)
    except SourceError as exc:
        return _source_result(key, "skipped", error_code=exc.code, error_message=exc.message), 0
    meta = adapter.get_source_metadata()
    if not meta.supports_search:
        return _source_result(key, "skipped", error_code="source_not_searchable"), 0
    if meta.requires_board_token:
        if not boards:
            return _source_result(
                key, "skipped", error_code="no_board_subscriptions", error_message="Add a company board to search it."
            ), 0
        queries = [replace(base, board_token=b.board_token, company_name=b.company_name or None) for b in boards]
    else:
        queries = [base]

    bucket = source_bucket(key, meta.rate_limit_per_minute)
    counts = {"fetched": 0, "new": 0, "duplicates": 0}
    updated = 0
    errors: list[tuple[str | None, str, str]] = []
    for query in queries:
        cursor: str | None = None
        try:
            for _page in range(MAX_PAGES_PER_QUERY):
                if not bucket.try_acquire():
                    raise SourceRateLimited(f"{meta.name} rate limit reached; try again in a minute.")
                page = adapter.search_jobs(query, cursor)
                counts["fetched"] += len(page.jobs)
                for job in page.jobs:
                    if not matches_query(job, query, now):
                        continue
                    if max_jobs is not None and counts["new"] + counts["duplicates"] >= max_jobs:
                        break
                    listing, outcome = upsert_job(user, job, now=now)
                    if collect is not None and str(listing.pk) not in collect:
                        collect.append(str(listing.pk))
                    if outcome == UpsertOutcome.NEW:
                        counts["new"] += 1
                    else:
                        counts["duplicates"] += 1
                        updated += outcome == UpsertOutcome.UPDATED
                cursor = page.next_cursor
                if not cursor or (max_jobs is not None and counts["new"] + counts["duplicates"] >= max_jobs):
                    break
        except SourceError as exc:
            errors.append((query.board_token, exc.code, exc.message))
        except Exception:
            logger.exception("Job source crashed", extra={"source": key})
            errors.append((query.board_token, "internal_error", "The source failed unexpectedly."))

    if not errors:
        return _source_result(key, "completed", **counts), updated
    message = "; ".join(f"{board}: {msg}" if board else msg for board, _, msg in errors)[:500]
    all_failed = len(errors) == len(queries)
    return _source_result(
        key,
        "failed" if all_failed else "completed",
        error_code=errors[0][1] if all_failed else "partial_failure",
        error_message=message,
        **counts,
    ), updated


@dataclass(frozen=True)
class SingleSourceResult:
    result: dict[str, Any]  # same shape as one entry of JobSearchRun.sources
    updated: int
    listing_ids: list[str]


def searchable_sources(user: Any) -> tuple[list[str], list[dict[str, Any]]]:
    """(keys that can run now, skipped results for sources that cannot), for agent workflows."""
    registry = sources.get_registry()
    boards = set(JobBoardSubscription.objects.for_user(user).values_list("source_key", flat=True))
    runnable, skipped = [], []
    for adapter in registry.enabled():
        meta = adapter.get_source_metadata()
        if not meta.supports_search:
            continue
        if meta.requires_board_token and meta.key not in boards:
            skipped.append(
                _source_result(
                    meta.key,
                    "skipped",
                    error_code="no_board_subscriptions",
                    error_message="Add a company board to search it.",
                )
            )
            continue
        runnable.append(meta.key)
    return runnable, skipped


def search_single_source(
    user: Any,
    source_key: str,
    *,
    keywords: list[str] | None = None,
    locations: list[str] | None = None,
    freshness_days: int | None = None,
    max_jobs: int | None = None,
    now: datetime | None = None,
    countries: list[str] | None = None,
) -> SingleSourceResult:
    """Search one source for the user and store what it finds (used by the job discovery agent).

    Same rules as a search run: local keyword, location, and freshness filtering; never raises for a
    source failure (the result carries the classified error).
    """
    now = now or timezone.now()
    registry = sources.get_registry()
    base = SourceQuery(
        keywords=tuple(_clean_list(keywords)),
        locations=tuple(_clean_list(locations)),
        freshness_days=freshness_days,
        countries=tuple(_clean_list(countries)),
    )
    boards = list(JobBoardSubscription.objects.for_user(user).filter(source_key=source_key))
    collected: list[str] = []
    result, updated = _run_source(user, registry, source_key, base, boards, now, collect=collected, max_jobs=max_jobs)
    return SingleSourceResult(result=result, updated=updated, listing_ids=collected)


def execute_search_run(run_id: Any) -> None:
    """Worker entry point. Idempotent: only a pending run is executed."""
    with transaction.atomic():
        run = (
            JobSearchRun.objects.select_for_update()
            .select_related("owner")
            .filter(pk=run_id, status=SearchRunStatus.PENDING)
            .first()
        )
        if run is None:
            return
        run.status, run.started_at = SearchRunStatus.RUNNING, timezone.now()
        run.save(update_fields=["status", "started_at", "updated_at"])

    user, now = run.owner, timezone.now()
    try:
        registry = sources.get_registry()
        q = run.query
        base = SourceQuery(
            keywords=tuple(q.get("keywords") or ()),
            locations=tuple(q.get("locations") or ()),
            freshness_days=q.get("freshness_days"),
            countries=tuple(q.get("countries") or ()),
        )
        keys = q.get("sources") or [a.key for a in registry.enabled() if a.get_source_metadata().supports_search]
        boards: dict[str, list[JobBoardSubscription]] = {}
        for sub in JobBoardSubscription.objects.for_user(user):
            boards.setdefault(sub.source_key, []).append(sub)

        results, updated = [], 0
        for key in keys:
            result, source_updated = _run_source(user, registry, key, base, boards.get(key, []), now)
            results.append(result)
            updated += source_updated
    except Exception:
        logger.exception("Job search run crashed", extra={"run_id": str(run_id)})
        run.status, run.completed_at = SearchRunStatus.FAILED, timezone.now()
        run.save(update_fields=["status", "completed_at", "updated_at"])
        record("jobs.search_completed", actor=user, target=run, status=run.status)
        return

    attempted = [r for r in results if r["status"] != "skipped"]
    failed = [r for r in attempted if r["status"] == "failed"]
    partial = [r for r in attempted if r["error_code"]]
    if attempted and len(failed) == len(attempted):
        run.status = SearchRunStatus.FAILED
    elif partial:
        run.status = SearchRunStatus.COMPLETED_WITH_ERRORS
    else:
        run.status = SearchRunStatus.COMPLETED
    duplicates = sum(r["duplicates"] for r in results)
    run.sources = results
    run.totals = {
        "fetched": sum(r["fetched"] for r in results),
        "new": sum(r["new"] for r in results),
        "updated": updated,
        "duplicates": duplicates - updated,
    }
    run.completed_at = timezone.now()
    run.save(update_fields=["status", "sources", "totals", "completed_at", "updated_at"])
    record("jobs.search_completed", actor=user, target=run, status=run.status, new=run.totals["new"])


def mark_stale_listings(now: datetime | None = None) -> int:
    """Active listings no source has confirmed for 7 days become stale (shown, but flagged)."""
    cutoff = (now or timezone.now()) - STALE_AFTER
    return JobListing.objects.filter(status=ListingStatus.ACTIVE, last_verified_at__lt=cutoff).update(
        status=ListingStatus.STALE
    )
