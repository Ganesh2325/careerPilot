"""The job listing behind an application: its state, and what happens when it is removed or merged.

An application keeps its own copy of the job's identity. It is linked to another listing only when
that listing has the same ATS job id, or the same canonical URL with the same company and title, or
when the user confirmed the two listings are one job. Submitted applications are never changed.
"""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.agents.presenters import iso
from apps.audit.services import record
from apps.core.db import retry_on_conflict
from apps.core.exceptions import DomainError
from apps.jobs.dedup import canonicalize_url, extract_ats_id, normalize_company, normalize_title
from apps.jobs.models import JobListing, ListingStatus

from . import duplicates, services, state
from .models import ApprovalStatus, JobApplication

RELINKABLE = state.PRE_SUBMISSION
MAX_CANDIDATES = 5
_MESSAGES = {
    "open": "A source recently confirmed this listing.",
    "stale": "No source has recently confirmed that this job is open.",
    "closed": "The listing is closed.",
    "unavailable": "The listing was removed or merged and no verified replacement is linked.",
}


def _identities(job: JobListing) -> list[tuple[str, str]]:
    """(canonical URL, ATS key) of the listing and of every place it was seen."""
    own = duplicates.identity_of(job)
    found = [(own.canonical_url, own.ats_job_key)]
    for ref in job.source_references.all():
        ats = extract_ats_id(ref.source_url) if ref.source_url else None
        found.append((canonicalize_url(ref.source_url), f"{ats.provider}:{ats.job_id}" if ats else ""))
    return found


def verified(application: JobApplication, job: JobListing) -> bool:
    """Whether the server can tell that ``job`` is the job this application is for."""
    same_role = (
        normalize_company(job.company_name) == application.company_key
        and normalize_title(job.title) == application.title_key
    )
    identities = _identities(job)
    if application.ats_job_key:
        ats_keys = {ats for _, ats in identities if ats}
        if application.ats_job_key in ats_keys:
            return True
        if ats_keys:  # a different requisition, whatever the URL says
            return False
    url = application.canonical_url
    return bool(url) and same_role and any(url == other for other, _ in identities)


def _possible(application: JobApplication) -> list[JobListing]:
    query = Q(company_key=application.company_key)
    if application.canonical_url:
        query |= Q(canonical_url=application.canonical_url)
    if application.ats_job_key:
        query |= Q(ats_job_key=application.ats_job_key)
    rows = (
        JobListing.objects.for_user(application.owner)
        .filter(query)
        .exclude(pk=application.job_id)
        .exclude(status=ListingStatus.CLOSED)
        .order_by("-first_discovered_at")[:200]
    )
    return [job for job in rows if normalize_title(job.title) == application.title_key or verified(application, job)]


def _taken(application: JobApplication, job: JobListing) -> bool:
    """Another active application already uses this listing, or is for the same vacancy."""
    identity = duplicates.identity_of(job)
    return duplicates.active_strong(application.owner, identity, exclude=application.pk) is not None


def _replacements(application: JobApplication) -> tuple[list[JobListing], bool]:
    """Candidates to show, and whether they can be relinked (then only verified ones are shown)."""
    if application.job_id is not None or application.status not in RELINKABLE:
        return [], False
    possible = _possible(application)
    usable = [j for j in possible if verified(application, j) and not _taken(application, j)]
    return (usable or possible)[:MAX_CANDIDATES], bool(usable)


def can_relink(application: JobApplication) -> bool:
    return _replacements(application)[1]


def view(application: JobApplication) -> dict[str, Any]:
    """The API ``listing`` shape."""
    job = application.job
    if job is None:
        name = "unavailable"
    elif job.status == ListingStatus.CLOSED:
        name = "closed"
    elif job.status == ListingStatus.ACTIVE:
        name = "open"
    else:  # stale, or never verified: not claimed to be open
        name = "stale"
    candidates, usable = _replacements(application)
    message = _MESSAGES[name]
    if name == "unavailable" and candidates and not usable:
        message += " Similar listings exist, but none could be verified as the same job."
    return {
        "state": name,
        "job_id": str(job.pk) if job else None,
        "last_verified_at": iso(job.last_verified_at) if job else None,
        "posted_at": iso(job.posted_at) if job else (application.job_snapshot or {}).get("posted_at"),
        "message": message,
        "candidates": [
            {
                "job_id": str(c.pk),
                "title": c.title,
                "company_name": c.company_name,
                "location_text": c.location_text,
                "apply_url": c.apply_url,
            }
            for c in candidates
        ],
    }


def _link(application: JobApplication, job: JobListing, *, source: str, reason: str) -> None:
    """Point a locked, not yet submitted application at ``job``. An approval no longer applies."""
    approval = services.active_approval(application)
    if approval is not None:
        services.close_approval(
            application,
            approval,
            ApprovalStatus.INVALIDATED,
            reason="The listing was relinked.",
            reason_code="relinked",
        )
        application.approved_at = None
    application.job = job
    if application.status == state.PREPARING:
        application.preparation_token = ""  # the running worker may no longer write
        application.preparation_lease_expires_at = timezone.now()  # restart against the new listing
    if application.status == state.APPROVED:
        services.change_status(application, state.PREPARED, source=source, reason="The listing was relinked.")
    else:
        application.save()
    record("applications.relinked", actor=application.owner, target=application, job=str(job.pk), why=reason)


@retry_on_conflict
def relink(user: Any, application_id: Any, job_id: Any) -> JobApplication:
    with transaction.atomic():
        services.lock_owner(user)
        application = services.get_application(user, application_id, lock=True)
        if application.status not in RELINKABLE:
            raise DomainError("invalid_transition", "This application cannot be relinked.", status_code=409)
        job = JobListing.objects.for_user(user).filter(pk=job_id).first()
        if job is None:
            raise DomainError("not_found", "Job not found.", status_code=404)
        if application.job_id == job.pk:
            return application
        if not verified(application, job):
            raise DomainError(
                "listing_mismatch", "That listing could not be verified as the same job.", status_code=409
            )
        if _taken(application, job):
            raise DomainError("duplicate_application", "Another application uses that listing.", status_code=409)
        _link(application, job, source=services.USER_SOURCE, reason="verified identity")
    return services.revalidate(application, source=services.USER_SOURCE)


def relink_merged(user: Any, keep: JobListing, remove: JobListing) -> list[JobApplication]:
    """Before ``remove`` is deleted in a merge the user confirmed. Submitted records are left alone."""
    moved: list[JobApplication] = []
    rows = JobApplication.objects.for_user(user).filter(job=remove, status__in=RELINKABLE)
    for application in rows.select_for_update(of=("self",)):
        if not _taken(application, keep):
            _link(application, keep, source=services.SYSTEM_SOURCE, reason="merge confirmed by you")
            moved.append(application)
    return moved


def adopt(user: Any, job: JobListing) -> None:
    """Link an application whose listing was removed to a newly found copy of the same job."""
    query = Q(company_key=normalize_company(job.company_name))
    identity = duplicates.identity_of(job)
    if identity.ats_job_key:
        query |= Q(ats_job_key=identity.ats_job_key)
    rows = JobApplication.objects.for_user(user).filter(query, job__isnull=True, status__in=RELINKABLE)
    for row in rows.order_by("-created_at"):
        if not verified(row, job) or _taken(row, job):
            continue
        try:
            with transaction.atomic():
                application = services.get_application(user, row.pk, lock=True)
                if application.job_id is not None or application.status not in RELINKABLE:
                    continue
                _link(application, job, source=services.SYSTEM_SOURCE, reason="listing found again")
        except IntegrityError:  # another application took the listing first
            return
        services.revalidate(application)
        return
