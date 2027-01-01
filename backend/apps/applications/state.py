"""Application status state machine. Pure Python; no Django imports.

``withdrawn`` and ``rejected`` are final: nothing leaves them. ``submitted`` needs evidence (a
confirmation reference, or the user's own statement that contains one). Protected statuses are only
set by the service function that checks their preconditions, never from a free-form status update.
"""

from __future__ import annotations

SHORTLISTED = "shortlisted"
PREPARING = "preparing"
PREPARED = "prepared"
AWAITING_APPROVAL = "awaiting_approval"
APPROVED = "approved"
SUBMISSION_IN_PROGRESS = "submission_in_progress"
SUBMISSION_UNCONFIRMED = "submission_unconfirmed"
SUBMITTED = "submitted"
APPLICATION_RECEIVED = "application_received"
ASSESSMENT = "assessment"
INTERVIEW_SCHEDULED = "interview_scheduled"
INTERVIEW_COMPLETED = "interview_completed"
OFFER_RECEIVED = "offer_received"
REJECTED = "rejected"
WITHDRAWN = "withdrawn"
FAILED = "failed"

STATUSES: tuple[str, ...] = (
    SHORTLISTED,
    PREPARING,
    PREPARED,
    AWAITING_APPROVAL,
    APPROVED,
    SUBMISSION_IN_PROGRESS,
    SUBMISSION_UNCONFIRMED,
    SUBMITTED,
    APPLICATION_RECEIVED,
    ASSESSMENT,
    INTERVIEW_SCHEDULED,
    INTERVIEW_COMPLETED,
    OFFER_RECEIVED,
    REJECTED,
    WITHDRAWN,
    FAILED,
)

_EMPLOYER_STAGES = (APPLICATION_RECEIVED, ASSESSMENT, INTERVIEW_SCHEDULED, INTERVIEW_COMPLETED, OFFER_RECEIVED)
_END = (REJECTED, WITHDRAWN)

TRANSITIONS: dict[str, frozenset[str]] = {
    SHORTLISTED: frozenset({PREPARING, WITHDRAWN}),
    PREPARING: frozenset({PREPARED, AWAITING_APPROVAL, FAILED, WITHDRAWN}),
    PREPARED: frozenset({PREPARING, AWAITING_APPROVAL, WITHDRAWN}),
    AWAITING_APPROVAL: frozenset({PREPARING, PREPARED, APPROVED, WITHDRAWN}),
    APPROVED: frozenset(
        {PREPARING, PREPARED, AWAITING_APPROVAL, SUBMISSION_IN_PROGRESS, SUBMISSION_UNCONFIRMED, SUBMITTED, WITHDRAWN}
    ),
    SUBMISSION_IN_PROGRESS: frozenset({SUBMITTED, SUBMISSION_UNCONFIRMED, FAILED}),
    SUBMISSION_UNCONFIRMED: frozenset({SUBMITTED, *_END}),
    SUBMITTED: frozenset({*_EMPLOYER_STAGES, *_END}),
    APPLICATION_RECEIVED: frozenset({ASSESSMENT, INTERVIEW_SCHEDULED, INTERVIEW_COMPLETED, OFFER_RECEIVED, *_END}),
    ASSESSMENT: frozenset({INTERVIEW_SCHEDULED, INTERVIEW_COMPLETED, OFFER_RECEIVED, *_END}),
    INTERVIEW_SCHEDULED: frozenset({ASSESSMENT, INTERVIEW_COMPLETED, OFFER_RECEIVED, *_END}),
    INTERVIEW_COMPLETED: frozenset({ASSESSMENT, INTERVIEW_SCHEDULED, OFFER_RECEIVED, *_END}),
    OFFER_RECEIVED: frozenset(_END),
    REJECTED: frozenset(),
    WITHDRAWN: frozenset(),
    FAILED: frozenset({PREPARING, WITHDRAWN}),
}

# Set only by the service that checks approval or submission evidence.
PROTECTED = frozenset({APPROVED, SUBMISSION_IN_PROGRESS, SUBMISSION_UNCONFIRMED, SUBMITTED})
# What the user may report through the status endpoint.
USER_REPORTABLE = (*_EMPLOYER_STAGES, REJECTED, SUBMITTED)
# The application has not left CareerPilot yet.
PRE_SUBMISSION = frozenset({SHORTLISTED, PREPARING, PREPARED, AWAITING_APPROVAL, APPROVED, FAILED})
# Statuses in which the user may still change answers and the cover letter.
EDITABLE = frozenset({PREPARED, AWAITING_APPROVAL, APPROVED})
PREPARABLE = frozenset({SHORTLISTED, PREPARED, AWAITING_APPROVAL, APPROVED, FAILED})
INACTIVE = frozenset(_END)


class TransitionError(ValueError):
    pass


def check_transition(current: str, new: str, *, evidence: str = "", retrospective: bool = False) -> None:
    """Raise ``TransitionError`` unless ``current -> new`` is allowed."""
    if current not in TRANSITIONS or new not in TRANSITIONS:
        raise TransitionError("Unknown application status.")
    # A submission the user already made can be recorded from any status before submission.
    reported = retrospective and current in PRE_SUBMISSION and new in (SUBMITTED, SUBMISSION_UNCONFIRMED)
    if new not in TRANSITIONS[current] and not reported:
        raise TransitionError(f"An application cannot go from {current} to {new}.")
    if new == SUBMITTED and not evidence.strip():
        raise TransitionError("Marking an application as submitted needs a confirmation reference.")
