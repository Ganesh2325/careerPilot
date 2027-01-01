"""Submission adapters: the contract a future employer integration must meet.

No adapter is registered, so CareerPilot submits nothing and no API path calls this module. The
rules exist so that an adapter, if one is ever added, cannot submit without an active approval,
cannot submit twice for one idempotency key, and never reports a timeout as a submission.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import DomainError

from . import services, state, transitions
from .models import ApplicationSubmissionAttempt, ApprovalStatus


class SubmissionTimeout(Exception):
    """The adapter does not know whether the employer received the application."""


class SubmissionFailed(Exception):
    """The employer definitely did not receive the application."""


@dataclass(frozen=True)
class SubmissionResult:
    confirmation_reference: str = ""


class SubmissionAdapter(Protocol):
    channel: str

    def submit(self, package: dict[str, Any], *, idempotency_key: str) -> SubmissionResult: ...


ADAPTERS: dict[str, SubmissionAdapter] = {}  # empty in production on purpose


def submit_with_adapter(
    user: Any, application_id: Any, adapter: SubmissionAdapter, *, idempotency_key: str | None = None
) -> ApplicationSubmissionAttempt:
    services.refresh(services.get_application(user, application_id))
    with transaction.atomic():
        application = services.get_application(user, application_id, lock=True)
        attempts = ApplicationSubmissionAttempt.objects.for_user(user)
        approval = services.active_approval(application)
        current = services.current_approval(application)
        key = idempotency_key or (f"{adapter.channel}:{approval.pk}" if approval else "")
        existing = attempts.filter(idempotency_key=key).first() if key else None
        if existing is None and idempotency_key is None:
            existing = attempts.filter(application=application, channel=adapter.channel).last()
        if existing is not None:
            if existing.application_id != application.pk:
                raise DomainError("idempotency_conflict", "That key belongs to another application.", status_code=409)
            return existing
        if current is None or approval is None:
            raise DomainError("approval_required", "The application is not approved.", status_code=409)
        attempt = transitions.create_attempt(
            owner=user,
            application=application,
            approval=approval,
            attempt_number=application.submission_attempts.count() + 1,
            channel=adapter.channel,
            status="in_progress",
            idempotency_key=key,
            attempted_at=timezone.now(),
        )
        transitions.end_approval(approval, ApprovalStatus.USED)
        services.change_status(
            application, state.SUBMISSION_IN_PROGRESS, source=services.SYSTEM_SOURCE, reason="Submitting."
        )
        package = {"application_id": str(application.pk), "checksum": approval.checksum}

    reference, failure, new = "", "", state.SUBMISSION_UNCONFIRMED
    try:
        reference = adapter.submit(package, idempotency_key=key).confirmation_reference.strip()[:200]
        if reference:
            new = state.SUBMITTED
    except SubmissionFailed as exc:
        new, failure = state.FAILED, str(exc)[:300]
    except Exception as exc:  # timeouts and anything unexpected: the outcome is unknown
        failure = f"The outcome is unknown ({type(exc).__name__})."

    with transaction.atomic():
        application = services.get_application(user, application_id, lock=True)
        transitions.set_attempt_status(
            attempt,
            {state.SUBMITTED: "confirmed", state.FAILED: "failed"}.get(new, "unconfirmed"),
            confirmation_reference=reference,
            failure_message=failure,
        )
        services.change_status(
            application, new, source=services.SYSTEM_SOURCE, reason=failure or "Adapter result.", evidence=reference
        )
    return attempt
