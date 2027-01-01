"""The only module that writes the status of an application, approval, submission attempt or document.

Every status write is a compare-and-set against the value the caller read, so a caller holding an
out-of-date row gets 409 instead of overwriting a newer status. Application transitions check the
state machine and write history and audit rows. A static test
(tests/unit/test_status_writes.py) fails if another module writes these statuses.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.audit.services import log_event, record
from apps.core.exceptions import DomainError

from . import state
from .models import (
    ApplicationApproval,
    ApplicationDocument,
    ApplicationStatusHistory,
    ApplicationSubmissionAttempt,
    ApprovalStatus,
    JobApplication,
)

# An active approval ends once; nothing reactivates it.
APPROVAL_ENDS = frozenset(
    {ApprovalStatus.REVOKED, ApprovalStatus.EXPIRED, ApprovalStatus.INVALIDATED, ApprovalStatus.USED}
)
ATTEMPT_TRANSITIONS: dict[str, frozenset[str]] = {
    "in_progress": frozenset({"confirmed", "unconfirmed", "failed"}),
    "unconfirmed": frozenset({"confirmed"}),
}
ATTEMPT_INITIAL = frozenset({"in_progress", "confirmed", "unconfirmed"})


def _conflict() -> DomainError:
    return DomainError("conflict", "The application changed at the same time. Try again.", status_code=409)


def _invalid(message: str) -> DomainError:
    return DomainError("invalid_transition", message, status_code=409)


def _history(application: JobApplication, previous: str | None, new: str, source: str, reason: str) -> None:
    ApplicationStatusHistory.objects.create(
        owner_id=application.owner_id,
        application=application,
        previous_status=previous,
        new_status=new,
        change_source=source,
        reason=reason[:500],
    )
    record(
        "applications.status_changed",
        actor=application.owner,
        target=application,
        previous=previous,
        new=new,
        source=source,
    )


def create(*, change_source: str, **fields: Any) -> JobApplication:
    """A new application always starts as ``shortlisted``."""
    with transaction.atomic():
        application = JobApplication(status=state.SHORTLISTED, **fields)
        application.save(force_insert=True)
        _history(application, None, application.status, change_source, "Application draft created.")
    return application


def transition(
    application: JobApplication,
    new: str,
    *,
    source: str,
    reason: str = "",
    evidence: str = "",
    retrospective: bool = False,
) -> None:
    """Move to ``new`` and save the other changes on ``application``. Same status: only saves."""
    previous = application.status
    if previous == new:
        application.save()
        return
    try:
        state.check_transition(previous, new, evidence=evidence, retrospective=retrospective)
    except state.TransitionError as exc:
        raise _invalid(str(exc)) from exc
    now = timezone.now()
    with transaction.atomic():
        if not JobApplication._base_manager.filter(pk=application.pk, status=previous).update(status=new):
            raise _conflict()
        application.status = application._stored_status = new
        if new == state.SUBMITTED:
            application.submitted_at = application.submitted_at or now
            application.confirmed_at = now
        elif new == state.WITHDRAWN:
            application.withdrawn_at = now
        if new != state.PREPARING:  # any other status ends the preparation lease
            application.preparation_token = ""
            application.preparation_lease_expires_at = None
        application.save()
        _history(application, previous, new, source, reason)


def note(application: JobApplication, *, source: str, reason: str) -> None:
    """History and audit for something that happened without a status change (a restarted preparation)."""
    _history(application, application.status, application.status, source, reason)


def create_approval(**fields: Any) -> ApplicationApproval:
    approval = ApplicationApproval(status=ApprovalStatus.ACTIVE, **fields)
    approval._via_transitions = True
    approval.save(force_insert=True)
    return approval


def end_approval(approval: ApplicationApproval, new: str, *, reason: str = "", reason_code: str = "") -> None:
    if new not in APPROVAL_ENDS:
        raise _invalid("An approval cannot take that status.")
    now = timezone.now()
    changes: dict[str, Any] = {"status": new, "reason": reason[:300], "updated_at": now}
    if new == ApprovalStatus.REVOKED:
        changes["revoked_at"] = now
    active = ApplicationApproval._base_manager.filter(pk=approval.pk, status=ApprovalStatus.ACTIVE)
    if not active.update(**changes):
        raise _conflict()
    for name, value in changes.items():
        setattr(approval, name, value)
    approval._stored_status = new
    codes = {"reason_code": reason_code} if reason_code else {}
    record(f"applications.approval_{new}", actor=approval.owner, target=approval.application, **codes)
    if new in (ApprovalStatus.EXPIRED, ApprovalStatus.INVALIDATED):
        log_event(f"applications.approval_{new}", target=approval.application, **codes)


def create_attempt(*, status: str, **fields: Any) -> ApplicationSubmissionAttempt:
    if status not in ATTEMPT_INITIAL:
        raise _invalid("A submission attempt cannot start in that status.")
    attempt = ApplicationSubmissionAttempt(status=status, **fields)
    attempt._via_transitions = True
    attempt.save(force_insert=True)
    record("applications.submission_attempt", actor=attempt.owner, target=attempt.application, status=status)
    return attempt


def set_attempt_status(
    attempt: ApplicationSubmissionAttempt, new: str, *, confirmation_reference: str = "", failure_message: str = ""
) -> None:
    previous = attempt.status
    if new not in ATTEMPT_TRANSITIONS.get(previous, frozenset()):
        raise _invalid(f"A submission attempt cannot go from {previous} to {new}.")
    changes = {
        "status": new,
        "confirmation_reference": confirmation_reference[:200],
        "failure_message": failure_message[:300],
        "updated_at": timezone.now(),
    }
    rows = ApplicationSubmissionAttempt._base_manager.filter(pk=attempt.pk, status=previous)
    if not rows.update(**changes):
        raise _conflict()
    for name, value in changes.items():
        setattr(attempt, name, value)
    attempt._stored_status = new
    record("applications.submission_attempt", actor=attempt.owner, target=attempt.application, status=new)


def mark_documents_approved(documents: list[ApplicationDocument], approved_at: Any) -> None:
    ApplicationDocument.objects.filter(pk__in=[d.pk for d in documents]).update(
        status="approved", approved_at=approved_at
    )


def reset_documents(application: JobApplication) -> None:
    application.documents.filter(status="approved").update(status="draft", approved_at=None)
