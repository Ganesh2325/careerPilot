"""Application rules. The API, the preparation service, and agents all change data through here.

Every function takes the acting user and reads through ``for_user``. Status writes all go through
``transitions``, and every change to what an approval covers holds the application's row lock.
Approval is
given only by ``approve``, which the authenticated API calls for the owner; no agent tool calls it.
"""

from __future__ import annotations

import hashlib
import json
import logging
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status as http_status

from apps.audit.services import observe, record
from apps.core.db import retry_on_conflict
from apps.core.exceptions import DomainError
from apps.jobs.models import JobListing, ListingStatus
from apps.jobs.services import latest_match

from . import checks, duplicates, state, transitions
from .cover_letter import validate_letter
from .facts import letter_context
from .models import (
    ApplicationAnswer,
    ApplicationApproval,
    ApplicationDocument,
    ApplicationDuplicateDecision,
    ApplicationQuestion,
    ApplicationSubmissionAttempt,
    ApprovalStatus,
    CoverLetter,
    DocumentType,
    JobApplication,
    Readiness,
)
from .questions import USER_KEY_PREFIX, is_sensitive

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 50
USER_SOURCE, SYSTEM_SOURCE, AGENT_SOURCE = "user", "system", "agent"


def _error(code: str, message: str, status_code: int = 409, details: Any = None) -> DomainError:
    return DomainError(code, message, status_code=status_code, details=details)


def _not_found(what: str = "Application") -> DomainError:
    return _error("not_found", f"{what} not found.", http_status.HTTP_404_NOT_FOUND)


def get_application(user: Any, application_id: Any, *, lock: bool = False) -> JobApplication:
    rows = JobApplication.objects.for_user(user)
    if lock:
        rows = rows.select_for_update(of=("self",))
    found = rows.filter(pk=application_id).first()
    if found is None:
        raise _not_found()
    return found


def lock_applications_using(*, generation_id: Any = None, resume_id: Any = None) -> None:
    """Resume edits take the same row lock as approval. Call inside the editing transaction."""
    query = Q(resume_generation_id=generation_id) if generation_id else Q(resume_version__resume_id=resume_id)
    rows = JobApplication.objects.filter(query).select_for_update(of=("self",)).order_by("pk")
    list(rows.values_list("pk", flat=True))


def lock_applications_for_jobs(user: Any, job_ids: Any) -> None:
    """Before listings are changed in a merge: application rows are always locked before listing rows."""
    rows = JobApplication.objects.for_user(user).filter(job_id__in=job_ids).select_for_update(of=("self",))
    list(rows.order_by("pk").values_list("pk", flat=True))


change_status = transitions.transition


# Create ----------------------------------------------------------------------------------------


def _reference() -> str:
    return f"APP-{secrets.token_hex(4).upper()}"


def lock_owner(user: Any) -> None:
    """One application is created (or compared with the others) at a time per owner. Take this before any
    application row lock."""
    rows = type(user)._default_manager.select_for_update(no_key=True).filter(pk=user.pk)
    list(rows.values_list("pk", flat=True))


@retry_on_conflict
def create_application(
    user: Any,
    job_id: Any,
    *,
    source: str = USER_SOURCE,
    workflow: Any = None,
    criteria: dict[str, Any] | None = None,
) -> tuple[JobApplication, bool]:
    """A new draft, or the existing active application for this vacancy. 409 ``already_applied``."""
    try:
        with transaction.atomic():
            lock_owner(user)
            return _create(user, job_id, source=source, workflow=workflow, criteria=criteria)
    except DomainError as exc:
        if exc.error_code == "already_applied":  # reported after the rollback, so the record survives
            observe("applications.suspected_duplicate", actor=user, level=duplicates.STRONG, refused=True)
        raise


def _create(
    user: Any, job_id: Any, *, source: str, workflow: Any, criteria: dict[str, Any] | None
) -> tuple[JobApplication, bool]:
    job = JobListing.objects.for_user(user).filter(pk=job_id).first()
    if job is None:
        raise _not_found("Job")
    identity = duplicates.identity_of(job)
    found = duplicates.find_conflicts(user, identity)
    if found.already_applied is not None:
        raise _error(
            "already_applied",
            f"You already applied to this job ({found.already_applied.reference}).",
            details={"application_id": str(found.already_applied.pk)},
        )
    active = JobApplication.objects.for_user(user).filter(job=job).exclude(status__in=state.INACTIVE)
    existing = active.first()
    if existing is None:
        from . import listing

        listing.adopt(user, job)  # the same job found again after its listing was removed
        existing = active.first()
    if existing is None:
        existing = duplicates.active_strong(user, identity)  # another record of the same vacancy
    if existing is not None:
        return existing, False
    if job.status == ListingStatus.CLOSED:
        raise _error("job_closed", "This job is closed.")
    match = latest_match(user, job)
    try:
        with transaction.atomic():
            application = transitions.create(
                change_source=source,
                owner=user,
                job=job,
                reference=_reference(),
                job_title=job.title,
                company_name=job.company_name,
                location_text=job.location_text,
                canonical_url=identity.canonical_url,
                ats_job_key=identity.ats_job_key,
                company_key=identity.company_key,
                title_key=identity.title_key,
                location_key=identity.location_key,
                source=job.primary_source_key,
                application_url=job.apply_url or job.source_url,
                job_snapshot={
                    "title": job.title,
                    "company_name": job.company_name,
                    "location_text": job.location_text,
                    "apply_url": job.apply_url,
                    "description_hash": job.description_hash,
                    "posted_at": job.posted_at.isoformat() if job.posted_at else None,
                },
                criteria_snapshot={"request": checks.explicit_request(workflow.intent if workflow else None, criteria)},
                workflow=workflow,
                match_score=match.score if match else None,
                duplicate_warning=found.warning,
            )
    except IntegrityError:  # a concurrent request created it first
        existing = active.first()
        if existing is None:
            raise
        return existing, False
    record("applications.created", actor=user, target=application, job=str(job.pk), source=source)
    if found.warning:
        observe("applications.suspected_duplicate", actor=user, target=application, level=found.level)
    return application, True


# Documents, checksum, approvals ----------------------------------------------------------------


def _sha(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def latest_letter(application: JobApplication) -> CoverLetter | None:
    return application.cover_letters.order_by("-version").first()


def resume_content(application: JobApplication) -> dict[str, Any] | None:
    generation, version = application.resume_generation, application.resume_version
    if generation is None and version is None:
        return None
    return {
        "generation_id": str(generation.pk) if generation else None,
        "document": _sha(generation.document) if generation else None,
        "version_id": str(version.pk) if version else None,
        "version_sha256": version.sha256 if version else None,
        "deleted": bool(version and version.resume.deleted_at),
    }


def review_checksum(application: JobApplication) -> str:
    """Covers the resume, the cover letter text, and every answer."""
    letter = latest_letter(application)
    answers = [
        [q.key, q.label, answer.text, bool(answer.confirmed_at)]
        for q in application.questions.select_related("answer").order_by("key")
        if (answer := getattr(q, "answer", None)) is not None
    ]
    return _sha({"resume": resume_content(application), "letter": letter.text if letter else None, "answers": answers})


def sync_documents(application: JobApplication) -> list[ApplicationDocument]:
    """Record a new document version whenever the resume or cover letter content changes."""
    wanted: list[tuple[str, str, dict[str, Any]]] = []
    content = resume_content(application)
    if content is not None:
        wanted.append(
            (
                DocumentType.RESUME,
                _sha(content),
                {
                    "resume_version": application.resume_version,
                    "generation": application.resume_generation,
                },
            )
        )
    letter = latest_letter(application)
    if letter is not None:
        wanted.append((DocumentType.COVER_LETTER, _sha([letter.version, letter.text]), {"cover_letter": letter}))
    current = []
    for kind, checksum, links in wanted:
        latest = application.documents.filter(type=kind).order_by("-version").first()
        if latest is None or latest.checksum != checksum:
            latest = ApplicationDocument.objects.create(
                owner_id=application.owner_id,
                application=application,
                type=kind,
                version=(latest.version if latest else 0) + 1,
                checksum=checksum,
                **links,
            )
        current.append(latest)
    return current


def active_approval(application: JobApplication) -> ApplicationApproval | None:
    return application.approvals.filter(status=ApprovalStatus.ACTIVE).first()


def close_approval(
    application: JobApplication,
    approval: ApplicationApproval,
    status: str,
    *,
    reason: str = "",
    reason_code: str = "",
) -> None:
    transitions.end_approval(approval, status, reason=reason, reason_code=reason_code)
    transitions.reset_documents(application)


def _ready_status(application: JobApplication) -> str:
    return state.AWAITING_APPROVAL if application.readiness == Readiness.READY else state.PREPARED


def _assess(application: JobApplication) -> None:
    """Store fresh quality results on the (locked) application."""
    quality = checks.run(application)
    if application.preparation_error:
        quality["blocking_findings"].insert(0, application.preparation_error)
        quality["passed"] = False
    application.quality = quality
    application.readiness = Readiness.BLOCKED if application.preparation_error else checks.readiness(quality)


@retry_on_conflict
def refresh(application: JobApplication) -> JobApplication:
    """End an approval that may no longer be used: it expired, what would be sent changed, or a blocking
    rule about the job now applies."""
    if application.status != state.APPROVED:
        return application
    with transaction.atomic():
        locked = get_application(application.owner, application.pk, lock=True)
        if locked.status != state.APPROVED:
            return locked
        checks.lock_job(locked)
        approval = active_approval(locked)
        ended = ApprovalStatus.INVALIDATED
        if approval is not None and approval.expires_at <= timezone.now():
            ended, code, reason = ApprovalStatus.EXPIRED, "expired", "The approval expired."
        elif approval is None:
            code, reason = "no_approval", "There is no active approval."
        elif approval.checksum != review_checksum(locked):
            code, reason = "changed", "The approval no longer applies: the documents or answers changed."
        elif blockers := checks.job_blockers(locked):
            code, reason = blockers[0][0], f"The approval no longer applies: {blockers[0][1]}"
        else:
            return locked
        if approval is not None:
            close_approval(locked, approval, ended, reason=reason, reason_code=code)
        if code == "job_unavailable":
            observe("applications.listing_unavailable", actor=locked.owner, target=locked)
        sync_documents(locked)
        locked.approved_at = None
        _assess(locked)
        change_status(locked, _ready_status(locked), source=SYSTEM_SOURCE, reason=reason)
    return locked


def sync_approvals(user: Any = None) -> int:
    """Revalidate approved applications: one user's (on read) or everyone's (the beat task)."""
    rows = JobApplication.objects.for_user(user) if user is not None else JobApplication.objects.all()
    ended = 0
    for application in rows.filter(status=state.APPROVED).select_related("owner").order_by("pk"):
        try:
            ended += refresh(application).status != state.APPROVED
        except Exception as exc:  # one broken row must not leave the others approved
            if user is not None:
                raise
            logger.error(
                "Could not revalidate an approval",
                extra={"application_id": str(application.pk), "error_type": type(exc).__name__},
            )
    return ended


@retry_on_conflict
def revalidate(application: JobApplication, *, source: str = SYSTEM_SOURCE, token: str = "") -> JobApplication:
    """Re-run the quality checks and move a prepared application in or out of the approval queue."""
    refresh(application)
    with transaction.atomic():
        # Re-read under a lock so a concurrent withdrawal is never overwritten.
        current = get_application(application.owner, application.pk, lock=True)
        if current.prepared_at is None or current.status not in state.EDITABLE | {state.PREPARING}:
            return current
        if current.status == state.PREPARING and (not token or token != current.preparation_token):
            return current  # only the preparation holding the lease may finish it
        sync_documents(current)
        _assess(current)
        if current.status == state.APPROVED:
            current.save()
            return current
        ready = current.readiness == Readiness.READY
        reason = "Ready for your review." if ready else "Needs attention before approval."
        change_status(current, _ready_status(current), source=source, reason=reason)
    return current


# Duplicates ------------------------------------------------------------------------------------


def duplicate_conflicts(application: JobApplication) -> duplicates.Conflicts:
    return duplicates.find_conflicts(
        application.owner, duplicates.identity_of_application(application), exclude=application.pk
    )


@retry_on_conflict
def confirm_separate(user: Any, application_id: Any) -> JobApplication:
    """The user says the possible duplicates shown are different vacancies. Strong matches stay."""
    with transaction.atomic():
        lock_owner(user)
        application = get_application(user, application_id, lock=True)
        others = [m.application for m in duplicate_conflicts(application).matches if m.level == duplicates.POSSIBLE]
        if not others:
            return application
        for other in others:
            first, second = sorted((application, other), key=lambda a: a.pk)
            ApplicationDuplicateDecision.objects.get_or_create(owner=user, first=first, second=second)
        for row in (application, *others):
            row.duplicate_warning = duplicate_conflicts(row).warning
            row.save(update_fields=["duplicate_warning", "updated_at"])
        record("applications.duplicate_dismissed", actor=user, target=application, count=len(others))
    return revalidate(application, source=USER_SOURCE)


# User edits ------------------------------------------------------------------------------------


def editable(user: Any, application_id: Any) -> JobApplication:
    application = refresh(get_application(user, application_id))
    if application.status not in state.EDITABLE:
        raise _error("invalid_transition", "This application cannot be edited in its current status.")
    return application


@contextmanager
def editing(user: Any, application_id: Any) -> Iterator[JobApplication]:
    """A locked, editable application. The change and its effect on approval commit together."""
    editable(user, application_id)  # expires an old approval even if the edit then fails
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        if application.status not in state.EDITABLE:
            raise _error("invalid_transition", "This application cannot be edited in its current status.")
        yield application
        revalidate(application, source=USER_SOURCE)


def update_details(user: Any, application_id: Any, data: dict[str, Any]) -> JobApplication:
    application = get_application(user, application_id)
    for key in ("user_notes", "next_followup_at"):
        if key in data:
            setattr(application, key, data[key])
    application.save(update_fields=[*data, "updated_at"])
    record("applications.updated", actor=user, target=application, fields=sorted(data))
    return application


@retry_on_conflict
def delete_application(user: Any, application_id: Any) -> None:
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        if not can_delete(application):
            raise _error("cannot_delete", "An application that may have been submitted cannot be deleted.")
        record("applications.deleted", actor=user, target=application)
        application.delete()


def can_delete(application: JobApplication) -> bool:
    return (
        application.submitted_at is None
        and application.status not in (state.SUBMISSION_IN_PROGRESS, state.SUBMISSION_UNCONFIRMED)
        and not application.submission_attempts.exists()
    )


def save_answers(user: Any, application_id: Any, answers: list[dict[str, Any]]) -> JobApplication:
    with editing(user, application_id) as application:
        questions = {q.pk: q for q in application.questions.all()}
        for entry in answers:
            question = questions.get(entry["question_id"])
            if question is None:
                raise _not_found("Question")
            text = entry["text"].strip()
            if (
                text
                and question.field_type in ("select", "radio")
                and question.options
                and text not in question.options
            ):
                raise _error("invalid_option", f"Choose one of the options for '{question.label}'.", 400)
            answer = ApplicationAnswer.objects.get(question=question)
            changed = text != answer.text
            confirm = bool(entry.get("confirm")) and bool(text)
            if changed:
                answer.text, answer.source, answer.verified_fact_ids = text, "user" if text else "none", []
                answer.confirmed_at, answer.user_edited = None, True
            if confirm:
                answer.confirmed_at, answer.user_edited = timezone.now(), True
            elif question.sensitive:
                answer.confirmed_at = None
            classify(question, answer)
            answer.save()
        record("applications.answers_saved", actor=user, target=application, count=len(answers))
    return application


def classify(question: ApplicationQuestion, answer: ApplicationAnswer) -> None:
    """Set the classification and confirmation flag from the question and the current answer."""
    text, confirmed = answer.text, answer.confirmed_at is not None
    if question.field_type == "file":
        kind, needs = "unsupported_field", False
    elif question.sensitive:
        kind = "user_confirmed_value" if confirmed and text else "sensitive_confirmation_required"
        needs = not confirmed and bool(text or question.required)
    elif not text:
        kind, needs = ("requires_user_input" if question.required else "optional_unanswered"), False
    elif answer.source == "verified_profile":
        kind, needs = "verified_profile_value", False
    else:
        kind, needs = "user_confirmed_value", False
    answer.classification, answer.requires_confirmation = kind, needs


def add_question(user: Any, application_id: Any, data: dict[str, Any]) -> JobApplication:
    label = " ".join(data["label"].split())
    options = [o for o in (str(x).strip() for x in data.get("options") or []) if o]
    with editing(user, application_id) as application:
        if application.questions.count() >= MAX_QUESTIONS:
            raise _error("too_many_questions", f"An application can hold {MAX_QUESTIONS} questions.", 400)
        last = application.questions.order_by("-order").values_list("order", flat=True).first() or 0
        question = ApplicationQuestion.objects.create(
            owner=user,
            application=application,
            key=f"{USER_KEY_PREFIX}{secrets.token_hex(6)}",
            label=label,
            field_type=data["field_type"],
            required=data["required"],
            sensitive=is_sensitive(" ".join((label, *options))),
            options=options,
            order=last + 1,
        )
        answer = ApplicationAnswer(owner=user, application=application, question=question)
        classify(question, answer)
        answer.save()
        record("applications.question_added", actor=user, target=application)
    return application


def delete_question(user: Any, application_id: Any, question_id: Any) -> JobApplication:
    with editing(user, application_id) as application:
        question = application.questions.filter(pk=question_id).first()
        if question is None:
            raise _not_found("Question")
        if not question.key.startswith(USER_KEY_PREFIX):
            raise _error("cannot_delete_question", "Only questions you added can be removed.")
        question.delete()
        record("applications.question_removed", actor=user, target=application)
    return application


def store_letter(application: JobApplication, *, text: str, tone: str, length: str, source: str) -> CoverLetter:
    """A new version, validated against the current verified facts. Unchanged text adds no version."""
    context = letter_context(application.owner, application)
    findings = validate_letter(text, context, strict=source == "llm")
    latest = latest_letter(application)
    if latest is not None and latest.text == text and latest.source == source:
        return latest
    return CoverLetter.objects.create(
        owner_id=application.owner_id,
        application=application,
        version=(latest.version if latest else 0) + 1,
        text=text,
        tone=tone,
        length=length,
        source=source,
        quality_passed=not findings,
        findings=findings,
    )


def edit_cover_letter(user: Any, application_id: Any, text: str) -> JobApplication:
    with editing(user, application_id) as application:
        latest = latest_letter(application)
        store_letter(
            application,
            text=text.replace("\r\n", "\n").strip(),
            tone=latest.tone if latest else "professional",
            length=latest.length if latest else "standard",
            source="user",
        )
        record("applications.cover_letter_edited", actor=user, target=application)
    return application


# Approval --------------------------------------------------------------------------------------


@retry_on_conflict
def approve(user: Any, application_id: Any, checksum: str) -> JobApplication:
    """The owner's approval of exactly what the checksum covers. Re-runs every quality check."""
    application = refresh(get_application(user, application_id))
    failure: DomainError | None = None
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        approval = active_approval(application)
        if application.status == state.APPROVED and approval is not None:
            if approval.checksum != checksum:
                raise _error("review_changed", "The application changed since you opened it. Review it again.")
            return application
        if application.status not in (state.PREPARED, state.AWAITING_APPROVAL):
            raise _error("invalid_transition", "This application is not waiting for approval.")
        checks.lock_job(application)
        documents = sync_documents(application)
        if checksum != review_checksum(application):
            raise _error("review_changed", "The application changed since you opened it. Review it again.")
        quality = checks.run(application)
        application.quality, application.readiness = quality, checks.readiness(quality)
        if application.readiness == Readiness.BLOCKED:
            failure = _error(
                "quality_blocked",
                "A quality check failed; fix it before approving.",
                details={"findings": quality["blocking_findings"]},
            )
        elif application.readiness != Readiness.READY:
            failure = _error(
                "missing_answers",
                "Some answers are missing or need your confirmation.",
                422,
                details={"findings": quality["blocking_findings"]},
            )
        if failure is not None:
            change_status(application, state.PREPARED, source=SYSTEM_SOURCE, reason=str(failure.detail))
        else:
            if application.status == state.PREPARED:
                change_status(application, state.AWAITING_APPROVAL, source=SYSTEM_SOURCE, reason="Checks passed.")
            now = timezone.now()
            versions = [f"{d.type} v{d.version}" for d in documents]
            transitions.create_approval(
                owner=user,
                application=application,
                checksum=checksum,
                document_versions=versions,
                approved_at=now,
                expires_at=now + timedelta(days=settings.APPLICATION_APPROVAL_TTL_DAYS),
            )
            transitions.mark_documents_approved(documents, now)
            application.approved_at = now
            application.approved_snapshot = {
                "checksum": checksum,
                "documents": versions,
                "resume": resume_content(application),
            }
            change_status(application, state.APPROVED, source=USER_SOURCE, reason="Approved by you.")
            record("applications.approved", actor=user, target=application)
    if failure is not None:
        raise failure
    return application


@retry_on_conflict
def revoke_approval(user: Any, application_id: Any) -> JobApplication:
    refresh(get_application(user, application_id))
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        approval = active_approval(application)
        if application.status != state.APPROVED or approval is None:
            raise _error("invalid_transition", "There is no approval to revoke.")
        close_approval(application, approval, ApprovalStatus.REVOKED, reason="You revoked the approval.")
        application.approved_at = None
        change_status(application, _ready_status(application), source=USER_SOURCE, reason="You revoked the approval.")
    return application


@retry_on_conflict
def withdraw(user: Any, application_id: Any, reason: str = "") -> JobApplication:
    """Also used for "reject": the user decides not to go ahead."""
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        if application.status == state.WITHDRAWN:
            return application
        approval = active_approval(application)
        if approval is not None:
            close_approval(application, approval, ApprovalStatus.REVOKED, reason="You withdrew the application.")
        change_status(application, state.WITHDRAWN, source=USER_SOURCE, reason=reason or "Withdrawn by you.")
    return application


# What happened outside CareerPilot -------------------------------------------------------------


def current_approval(application: JobApplication) -> ApplicationApproval | None:
    """The approval that allows a submission now. Call with the row lock held."""
    approval = active_approval(application)
    if application.status != state.APPROVED or approval is None:
        return None
    checks.lock_job(application)
    if approval.expires_at <= timezone.now() or approval.checksum != review_checksum(application):
        return None
    return None if checks.job_blockers(application) else approval


_AFTER_REPORT = frozenset(state.STATUSES) - state.PRE_SUBMISSION - {state.SUBMISSION_IN_PROGRESS}


def _repeated_report(
    application: JobApplication, attempt: ApplicationSubmissionAttempt, reference: str
) -> DomainError | None:
    """A report for an application that already has one. No new attempt: an unconfirmed submission can
    become confirmed, and nothing else changes."""
    if reference and attempt.status == "unconfirmed" and application.status == state.SUBMISSION_UNCONFIRMED:
        transitions.set_attempt_status(attempt, "confirmed", confirmation_reference=reference)
        change_status(
            application,
            state.SUBMITTED,
            source=USER_SOURCE,
            reason="You added the confirmation reference.",
            evidence=reference,
        )
        return None
    if not reference or reference == attempt.confirmation_reference:
        return None
    return _error("invalid_transition", "This submission is already recorded with a different outcome or reference.")


@retry_on_conflict
def mark_submitted(
    user: Any, application_id: Any, confirmation_reference: str = "", *, already_submitted: bool = False
) -> JobApplication:
    """The user says they submitted on the employer's site. CareerPilot submits nothing.

    An approval allows a future submission. Without a current one, only a submission the user says they
    already made is recorded, against the approval they had, and marked retrospective."""
    reference = confirmation_reference.strip()[:200]
    refresh(get_application(user, application_id))
    failure: DomainError | None = None
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        latest = application.submission_attempts.order_by("-attempt_number").first()
        if latest is not None and application.status in _AFTER_REPORT - {state.WITHDRAWN}:
            failure = _repeated_report(application, latest, reference)
        else:
            failure = _new_report(user, application, reference, already_submitted)
    if failure is not None:  # reported after the transaction, so the record survives
        observe(
            "applications.submission_unreconcilable",
            actor=user,
            target=application,
            code=getattr(failure, "error_code", ""),
            status=application.status,
        )
        raise failure
    return application


def _new_report(user: Any, application: JobApplication, reference: str, already_submitted: bool) -> DomainError | None:
    approval = current_approval(application)
    retrospective = approval is None
    if approval is None:
        approval = application.approvals.order_by("-approved_at").first() if already_submitted else None
        if approval is None:
            return _error("approval_required", "Approve the application before recording its submission.")
        if application.status not in state.PRE_SUBMISSION:
            return _error("invalid_transition", "A submission cannot be recorded for this application.")
    transitions.create_attempt(
        owner=user,
        application=application,
        approval=approval,
        attempt_number=application.submission_attempts.count() + 1,
        channel="manual",
        status="confirmed" if reference else "unconfirmed",
        idempotency_key=f"manual:{approval.pk}",
        attempted_at=timezone.now(),
        confirmation_reference=reference,
        retrospective=retrospective,
    )
    if approval.status == ApprovalStatus.ACTIVE:
        close_reason = "Used to record a submission."
        transitions.end_approval(approval, ApprovalStatus.USED, reason=close_reason if retrospective else "")
    reason = (
        "You reported a submission made outside CareerPilot after the approval ended"
        if retrospective
        else "You reported that you submitted it"
    )
    change_status(
        application,
        state.SUBMITTED if reference else state.SUBMISSION_UNCONFIRMED,
        source=USER_SOURCE,
        reason=reason + (" with a confirmation reference." if reference else " without a confirmation reference."),
        evidence=reference,
        retrospective=retrospective,
    )
    record(
        "applications.submission_reported",
        actor=user,
        target=application,
        confirmed=bool(reference),
        retrospective=retrospective,
    )
    return None


@retry_on_conflict
def update_status(user: Any, application_id: Any, new: str, note: str = "") -> JobApplication:
    note = note.strip()
    with transaction.atomic():
        application = get_application(user, application_id, lock=True)
        if new not in state.USER_REPORTABLE:
            raise _error("invalid_transition", "That status cannot be set here.")
        if new == state.SUBMITTED:
            if application.status != state.SUBMISSION_UNCONFIRMED:
                raise _error("invalid_transition", "Use 'mark submitted' on an approved application.")
            if not note:
                raise _error("invalid_transition", "Put the confirmation reference in the note.")
            attempt = application.submission_attempts.order_by("-attempt_number").first()
            if attempt is not None:
                transitions.set_attempt_status(attempt, "confirmed", confirmation_reference=note)
        if new == state.REJECTED:
            application.rejection_reason = note[:500]
        change_status(
            application,
            new,
            source=USER_SOURCE,
            reason=note or "Status reported by you.",
            evidence=note if new == state.SUBMITTED else "",
        )
    return application
