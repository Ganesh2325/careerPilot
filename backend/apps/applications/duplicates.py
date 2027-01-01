"""Has the user already applied to this job, or to one that looks like it? Owner-scoped, read-only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.db.models import Q

from apps.jobs.dedup import canonicalize_url, extract_ats_id, normalize_company, normalize_location, normalize_title

from . import state
from .models import JobApplication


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
class Conflicts:
    already_applied: JobApplication | None = None
    warning: str = ""
    unconfirmed: bool = False  # the same job has a submission nobody confirmed


def find_conflicts(user: Any, identity: Identity, *, exclude: Any = None) -> Conflicts:
    """``already_applied``: same job (URL, ATS id, or company+title+location) that was submitted.
    ``warning``: a probable duplicate. Probable duplicates are reported, never merged."""
    query = Q()
    if identity.job_id:
        query |= Q(job_id=identity.job_id)
    if identity.canonical_url:
        query |= Q(canonical_url=identity.canonical_url)
    if identity.ats_job_key:
        query |= Q(ats_job_key=identity.ats_job_key)
    if identity.company_key and identity.title_key:
        query |= Q(company_key=identity.company_key, title_key=identity.title_key)
    if not query:
        return Conflicts()
    rows = JobApplication.objects.for_user(user).filter(query)
    if exclude is not None:
        rows = rows.exclude(pk=exclude)
    warning = ""
    unconfirmed = False
    for other in rows.order_by("-created_at"):
        exact = (
            (identity.job_id and str(other.job_id) == identity.job_id)
            or (identity.canonical_url and other.canonical_url == identity.canonical_url)
            or (identity.ats_job_key and other.ats_job_key == identity.ats_job_key)
            or bool(
                identity.location_key
                and other.location_key == identity.location_key
                and other.company_key == identity.company_key
                and other.title_key == identity.title_key
            )
        )
        submitted = was_submitted(other)
        if submitted and exact:
            return Conflicts(already_applied=other)
        label = f"{other.job_title} at {other.company_name} ({other.reference})"
        if submitted:
            warning = f"You may have already applied: {label} was submitted."
        elif other.status == state.SUBMISSION_UNCONFIRMED:
            unconfirmed = unconfirmed or bool(exact)
            warning = f"You may have already applied: the submission of {label} is unconfirmed."
        elif other.status not in state.INACTIVE and not warning:
            warning = f"Looks like the same job as {label}."
    return Conflicts(warning=warning[:300], unconfirmed=unconfirmed)


def applied_job_ids(user: Any, job_ids: list[str]) -> list[str]:
    """Jobs the user applied to, including submissions that are still unconfirmed."""
    from apps.jobs.models import JobListing

    found = []
    for job in JobListing.objects.for_user(user).filter(pk__in=job_ids):
        conflicts = find_conflicts(user, identity_of(job))
        if conflicts.already_applied is not None or conflicts.unconfirmed:
            found.append(str(job.pk))
    return found
