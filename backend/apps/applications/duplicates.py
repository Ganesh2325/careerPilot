"""Has the user already applied to this job, or to one that looks like it? Owner-scoped, read-only.

strong    the same job record, the same canonical URL, or the same ATS provider and requisition id.
          Only a strong match counts as "already applied" or stops a second application.
possible  the same company and title (the location may differ or be missing). It is shown for the user
          to review, never blocks, and disappears once they say the two are different vacancies.

Applications are never merged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import Q

from apps.jobs.dedup import canonicalize_url, extract_ats_id, normalize_company, normalize_location, normalize_title

from . import state
from .models import ApplicationDuplicateDecision, JobApplication

STRONG, POSSIBLE, NONE = "strong", "possible", "none"


@dataclass(frozen=True)
class Identity:
    job_id: str
    canonical_url: str
    ats_job_key: str
    company_key: str
    title_key: str
    location_key: str


def identity_of(job: Any) -> Identity:
    url = job.apply_url or job.source_url
    ats = job.ats_job_key
    if not ats:
        found = extract_ats_id(url) if url else None
        ats = f"{found.provider}:{found.job_id}" if found else ""
    return Identity(
        job_id=str(job.pk),
        canonical_url=job.canonical_url or canonicalize_url(url),
        ats_job_key=ats,
        company_key=normalize_company(job.company_name),
        title_key=normalize_title(job.title),
        location_key=normalize_location(job.location_text),
    )


def identity_of_application(application: JobApplication) -> Identity:
    return Identity(
        job_id=str(application.job_id or ""),
        canonical_url=application.canonical_url,
        ats_job_key=application.ats_job_key,
        company_key=application.company_key,
        title_key=application.title_key,
        location_key=application.location_key,
    )


def was_submitted(application: JobApplication) -> bool:
    if application.submitted_at is not None:
        return True
    return application.status == state.REJECTED and application.submission_attempts.exists()


@dataclass(frozen=True)
class Match:
    application: JobApplication
    level: str  # strong | possible
    reason: str  # same_job | same_url | same_requisition | same_company_title[_location]


@dataclass(frozen=True)
class Conflicts:
    already_applied: JobApplication | None = None
    warning: str = ""
    unconfirmed: bool = False  # the same job has a submission nobody confirmed
    matches: tuple[Match, ...] = ()

    @property
    def level(self) -> str:
        levels = {m.level for m in self.matches}
        return STRONG if STRONG in levels else POSSIBLE if levels else NONE


def _strong_reason(identity: Identity, other: JobApplication) -> str:
    if identity.job_id and str(other.job_id) == identity.job_id:
        return "same_job"
    if identity.canonical_url and other.canonical_url == identity.canonical_url:
        return "same_url"
    if identity.ats_job_key and other.ats_job_key == identity.ats_job_key:
        return "same_requisition"
    return ""


def _strong_query(identity: Identity) -> Q:
    query = Q()
    if identity.job_id:
        query |= Q(job_id=identity.job_id)
    if identity.canonical_url:
        query |= Q(canonical_url=identity.canonical_url)
    if identity.ats_job_key:
        query |= Q(ats_job_key=identity.ats_job_key)
    return query


def active_strong(user: Any, identity: Identity, *, exclude: Any = None) -> JobApplication | None:
    """The active application for the same vacancy, if there is one."""
    query = _strong_query(identity)
    if not query:
        return None
    rows = JobApplication.objects.for_user(user).filter(query).exclude(status__in=state.INACTIVE)
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    return rows.order_by("created_at", "pk").first()


def _dismissed(user: Any, application_id: Any) -> set[Any]:
    """Applications the user said are a different vacancy from this one."""
    rows = ApplicationDuplicateDecision.objects.for_user(user).filter(
        Q(first_id=application_id) | Q(second_id=application_id)
    )
    return {other for pair in rows.values_list("first_id", "second_id") for other in pair if other != application_id}


def find_conflicts(user: Any, identity: Identity, *, exclude: Any = None) -> Conflicts:
    """``already_applied``: a strong match that was submitted. ``warning``: anything worth reviewing.

    ``exclude`` is the application asking; its "different vacancy" decisions are honoured."""
    query = _strong_query(identity)
    if identity.company_key and identity.title_key:
        query |= Q(company_key=identity.company_key, title_key=identity.title_key)
    if not query:
        return Conflicts()
    rows = JobApplication.objects.for_user(user).filter(query)
    dismissed: set[Any] = set()
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
        dismissed = _dismissed(user, exclude)
    already: JobApplication | None = None
    warning = ""
    unconfirmed = False
    matches: list[Match] = []
    for other in rows.order_by("-created_at", "pk"):
        reason = _strong_reason(identity, other)
        level = STRONG if reason else POSSIBLE
        if not reason:
            if other.pk in dismissed:
                continue
            same_place = identity.location_key and other.location_key == identity.location_key
            reason = "same_company_title_location" if same_place else "same_company_title"
        submitted = was_submitted(other)
        pending = other.status == state.SUBMISSION_UNCONFIRMED
        if not (submitted or pending or other.status not in state.INACTIVE):
            continue
        matches.append(Match(other, level, reason))
        label = f"{other.job_title} at {other.company_name} ({other.reference})"
        if submitted:
            if level == STRONG:
                already = already or other
            warning = f"You may have already applied: {label} was submitted."
        elif pending:
            unconfirmed = unconfirmed or level == STRONG
            warning = f"You may have already applied: the submission of {label} is unconfirmed."
        elif not warning:
            warning = f"Looks like the same job as {label}."
    return Conflicts(already, warning[:300], unconfirmed, tuple(matches))


def applied_job_ids(user: Any, job_ids: list[str]) -> list[str]:
    """Jobs the user applied to, including submissions that are still unconfirmed."""
    from apps.jobs.models import JobListing

    found = []
    for job in JobListing.objects.for_user(user).filter(pk__in=job_ids):
        conflicts = find_conflicts(user, identity_of(job))
        if conflicts.already_applied is not None or conflicts.unconfirmed:
            found.append(str(job.pk))
    return found
