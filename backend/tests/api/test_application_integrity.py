"""Approvals against job conditions, retrospective reports, duplicate identity, repeated reports, and
what is logged about them."""

from __future__ import annotations

import json
import logging
from datetime import timedelta
from typing import Any

import pytest
from django.db import IntegrityError, OperationalError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.agents.models import AgentWorkflow
from apps.applications import preparation, services, tasks, transitions
from apps.applications.models import (
    ApplicationApproval,
    ApplicationDuplicateDecision,
    ApplicationSubmissionAttempt,
    JobApplication,
)
from apps.audit.models import AuditLog
from apps.core.exceptions import DomainError, api_exception_handler
from apps.jobs.models import JobListing
from apps.preferences.models import CareerSearchProfile, CompanyPreference
from tests.api import test_applications
from tests.api.test_applications import (
    APPS,
    act,
    approved,
    create,
    create_job,
    get,
    prepared,
)

facts, transport = test_applications.facts, test_applications.transport  # fixtures
GREENHOUSE = "https://boards.greenhouse.io/acme/jobs/"


def row(app: dict[str, Any]) -> JobApplication:
    return JobApplication.objects.get(pk=app["id"])


def save_preferences(user: User, **values: Any) -> CareerSearchProfile:
    profile, _ = CareerSearchProfile.objects.update_or_create(
        owner=user, name="Saved", defaults={"is_default": True, "target_titles": ["Developer"], **values}
    )
    return profile


def age_job(app: dict[str, Any], days: int) -> None:
    JobListing.objects.filter(pk=app["job_id"]).update(posted_at=timezone.now() - timedelta(days=days))


def report(client: APIClient, app: dict[str, Any], expect: int = 200, **body: Any) -> dict[str, Any]:
    return act(client, app["id"], "mark-submitted", body, expect=expect)


# Approval validity --------------------------------------------------------------------------------


def close(app: dict[str, Any], user: User) -> None:
    JobListing.objects.filter(pk=app["job_id"]).update(status="closed")


def reject(app: dict[str, Any], user: User) -> None:
    JobListing.objects.filter(pk=app["job_id"]).update(user_state="rejected")


def remove(app: dict[str, Any], user: User) -> None:
    JobListing.objects.get(pk=app["job_id"]).delete()


def too_old(app: dict[str, Any], user: User) -> None:
    save_preferences(user, posting_freshness_days=10)
    age_job(app, 11)


def exclude_company(app: dict[str, Any], user: User) -> None:
    CompanyPreference.objects.create(
        owner=user, kind="excluded", name="Northwind Demo Labs", normalized_name="northwind demo labs"
    )


def submitted_elsewhere(app: dict[str, Any], user: User) -> None:
    """Another application for the same link was submitted (data from before identity was enforced)."""
    other = row(app)
    other.pk, other.job, other.reference = None, None, "APP-OTHER"
    other.submitted_at, other._via_transitions = timezone.now(), True
    other.status, other._state.adding = "shortlisted", True
    other.save(force_insert=True)


@pytest.mark.parametrize(
    ("change", "code", "words"),
    [
        (close, "job_closed", "closed"),
        (reject, "job_rejected", "rejected this job"),
        (remove, "job_unavailable", "no longer exists"),
        (too_old, "preferences", "more than 10 days ago"),
        (exclude_company, "preferences", "excluded"),
        (submitted_elsewhere, "duplicate", "already applied"),
    ],
)
def test_the_sweep_ends_an_approval_when_a_job_rule_blocks(
    client: APIClient, user: User, facts: dict[str, str], change: Any, code: str, words: str
) -> None:
    app = approved(client)
    change(app, user)
    assert tasks.revalidate_approvals() == 1
    after = get(client, app["id"])
    assert after["status"] == "prepared"
    assert after["approval_state"]["status"] == "invalidated"
    assert words in after["approval_state"]["reason"]
    assert after["readiness"] == "blocked"
    assert "approve" not in after["allowed_actions"]
    assert after["history"][-1]["reason"] == after["approval_state"]["reason"]
    audit = AuditLog.objects.get(action="applications.approval_invalidated")
    assert audit.metadata == {"reason_code": code}
    assert report(client, app, 409)["error"]["code"] == "approval_required"


def test_reading_also_revalidates(client: APIClient, facts: dict[str, str]) -> None:
    approved(client)
    JobListing.objects.update(status="closed")
    assert client.get(APPS).json()["results"][0]["status"] == "prepared"


def test_warnings_soft_preferences_and_unstated_dates_keep_the_approval(
    client: APIClient, user: User, facts: dict[str, str]
) -> None:
    app = approved(client)
    save_preferences(user, posting_freshness_days=1, preferred_salary=10_000_000, optional_skills=["Rust"])
    long_ago = timezone.now() - timedelta(days=400)
    # Not verified for a year and marked stale: warnings only. No posting date is "not stated", and the
    # discovery and verification times never stand in for it.
    JobListing.objects.update(status="stale", posted_at=None, last_verified_at=long_ago, first_discovered_at=long_ago)
    assert tasks.revalidate_approvals() == 0
    assert get(client, app["id"])["status"] == "approved"


def test_latest_preferences_apply_unless_the_request_stated_a_value(
    client: APIClient, user: User, facts: dict[str, str]
) -> None:
    save_preferences(user, posting_freshness_days=5)
    job = create_job(client)
    JobListing.objects.update(posted_at=timezone.now() - timedelta(days=20))
    workflow = AgentWorkflow.objects.create(owner=user, user_message="last 30 days", intent={"freshness_days": 30})
    application, _ = services.create_application(
        user, job["id"], workflow=workflow, criteria={"freshness_days": 30, "locations": ["Berlin"]}
    )
    # Only what the request stated is kept: the merged copy's other values are not.
    assert application.criteria_snapshot == {"request": {"freshness_days": 30}}
    app = act(client, str(application.pk), "prepare")
    assert app["status"] == "awaiting_approval", app["blockers"]
    app = act(client, app["id"], "approve", {"checksum": app["review_checksum"]})
    # A preference the request did not state is read as it is saved now.
    save_preferences(user, posting_freshness_days=5, locations=["Berlin"])
    assert get(client, app["id"])["status"] == "prepared"


# Retrospective reports ----------------------------------------------------------------------------


def expire(app: dict[str, Any]) -> None:
    ApplicationApproval.objects.update(expires_at=timezone.now() - timedelta(seconds=1))


def edit(app: dict[str, Any], client: APIClient) -> None:
    act(client, app["id"], "cover-letter", {"text": app["cover_letter"]["text"] + "\n\nThank you."})


@pytest.mark.parametrize("ended", ["expired", "invalidated", "revoked", "closed"])
@pytest.mark.parametrize("reference", ["", "ACK-7"])
def test_a_past_submission_is_recorded_after_the_approval_ended(
    client: APIClient, facts: dict[str, str], ended: str, reference: str
) -> None:
    app = approved(client)
    approval = ApplicationApproval.objects.get()
    if ended == "expired":
        expire(app)
    elif ended == "invalidated":
        edit(app, client)
    elif ended == "revoked":
        act(client, app["id"], "revoke-approval")
    else:
        JobListing.objects.update(status="closed")
    before = get(client, app["id"])
    assert "report_past_submission" in before["allowed_actions"]
    assert report(client, app, 409, confirmation_reference=reference)["error"]["code"] == "approval_required"
    after = report(client, app, confirmation_reference=reference, already_submitted=True)
    assert after["status"] == ("submitted" if reference else "submission_unconfirmed")
    assert bool(after["submitted_at"]) == bool(reference)
    (attempt,) = after["submission_attempts"]
    assert (attempt["retrospective"], attempt["channel"]) == (True, "manual")
    assert ApplicationSubmissionAttempt.objects.get().approval_id == approval.pk
    assert any("CareerPilot did not submit it" in w for w in after["warnings"])
    if ended == "closed":
        assert "The job is closed." in after["warnings"]
    assert "report_past_submission" not in after["allowed_actions"]
    assert "made outside CareerPilot" in after["history"][-1]["reason"]


def test_a_retrospective_report_is_not_blocked_by_a_duplicate(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    submitted_elsewhere(app, User.objects.get())
    after = report(client, app, confirmation_reference="ACK", already_submitted=True)
    assert after["status"] == "submitted"
    assert any("already applied" in w for w in after["warnings"])


def test_no_past_submission_without_an_approval_or_after_withdrawal(client: APIClient, facts: dict[str, str]) -> None:
    app = prepared(client)
    assert report(client, app, 409, already_submitted=True)["error"]["code"] == "approval_required"
    act(client, app["id"], "approve", {"checksum": app["review_checksum"]})
    act(client, app["id"], "withdraw")
    assert report(client, app, 409, already_submitted=True)["error"]["code"] == "invalid_transition"
    assert not ApplicationSubmissionAttempt.objects.exists()
    assert AuditLog.objects.filter(action="applications.submission_unreconcilable").count() == 2


# Repeated reports ---------------------------------------------------------------------------------


def test_repeated_reports_add_nothing_and_only_upgrade(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    approval = ApplicationApproval.objects.get()
    assert report(client, app)["status"] == "submission_unconfirmed"
    stale = ApplicationSubmissionAttempt.objects.get()
    assert report(client, app)["status"] == "submission_unconfirmed"
    assert report(client, app, confirmation_reference="ACK")["status"] == "submitted"
    for body in ({}, {"confirmation_reference": "ACK"}, {"already_submitted": True}):
        assert report(client, app, **body)["status"] == "submitted"
    error = report(client, app, 409, confirmation_reference="OTHER")
    assert error["error"]["code"] == "invalid_transition"
    (attempt,) = ApplicationSubmissionAttempt.objects.all()
    assert (attempt.status, attempt.confirmation_reference, attempt.approval_id) == ("confirmed", "ACK", approval.pk)
    assert attempt.retrospective is False
    with pytest.raises(DomainError):  # an out-of-date instance cannot write
        transitions.set_attempt_status(stale, "confirmed", confirmation_reference="STALE")
    with pytest.raises(DomainError):
        transitions.set_attempt_status(attempt, "unconfirmed")


def test_each_attempt_references_the_approval_it_used(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    first = ApplicationApproval.objects.get()
    act(client, app["id"], "revoke-approval")
    current = get(client, app["id"])
    act(client, app["id"], "approve", {"checksum": current["review_checksum"]})
    report(client, app, already_submitted=True)
    attempt = ApplicationSubmissionAttempt.objects.get()
    assert attempt.approval_id != first.pk
    assert attempt.approval is not None
    assert (attempt.approval.status, attempt.retrospective) == ("used", False)


# Duplicate identity -------------------------------------------------------------------------------


def submitted(client: APIClient, **job: Any) -> dict[str, Any]:
    app = approved(client, **job)
    return report(client, app, confirmation_reference="ACK")


def twin(app: dict[str, Any], **changes: Any) -> str:
    """A second job record (manual entry would merge exact duplicates)."""
    job = JobListing.objects.get(pk=app["job_id"])
    job.pk = None
    for name, value in changes.items():
        setattr(job, name, value)
    job.save()
    return str(job.pk)


def test_two_requisitions_are_only_a_possible_duplicate(client: APIClient, facts: dict[str, str]) -> None:
    app = submitted(client, apply_url=f"{GREENHOUSE}111")
    url = f"{GREENHOUSE}222"
    second = create(
        client,
        twin(app, apply_url=url, source_url=url, canonical_url=url, ats_job_key="greenhouse:222"),
    )
    assert second["duplicate"]["level"] == "possible"
    (match,) = second["duplicate"]["matches"]
    assert match == {
        "application_id": app["id"],
        "job_title": app["job_title"],
        "company_name": app["company_name"],
        "location_text": app["location_text"],
        "status": "submitted",
        "reason": "Same company, title and location",
    }
    assert "confirm_separate" in second["allowed_actions"]
    second = act(client, second["id"], "prepare")
    assert second["status"] == "awaiting_approval", second["blockers"]  # never blocks
    after = act(client, second["id"], "confirm-separate")
    assert after["duplicate"] == {"level": "none", "message": "", "matches": []}
    assert after["duplicate_warning"] is None
    assert not [w for w in after["warnings"] if "applied" in w]
    assert "confirm_separate" not in after["allowed_actions"]
    assert get(client, app["id"])["duplicate"]["level"] == "none"  # the decision covers the pair
    act(client, second["id"], "confirm-separate")
    assert ApplicationDuplicateDecision.objects.count() == 1
    assert JobApplication.objects.count() == 2  # never merged


def test_without_an_id_or_link_a_match_is_at_most_possible(client: APIClient, facts: dict[str, str]) -> None:
    app = submitted(client, apply_url="")
    assert (row(app).canonical_url, row(app).ats_job_key) == ("", "")
    second = create(client, twin(app))
    assert second["duplicate"]["level"] == "possible"


@pytest.mark.parametrize(
    "changes",
    [
        {"primary_source_key": "other_board", "title": "Renamed"},  # same link, another provider
        {"canonical_url": "https://elsewhere.example.com/x", "ats_job_key": "greenhouse:111"},
    ],
)
def test_a_strong_match_is_already_applied(client: APIClient, facts: dict[str, str], changes: dict[str, Any]) -> None:
    app = submitted(client, apply_url=f"{GREENHOUSE}111")
    error = create(client, twin(app, **changes), expect=409)
    assert error["error"]["code"] == "already_applied"
    assert AuditLog.objects.get(action="applications.suspected_duplicate").metadata["refused"] is True


def test_an_active_strong_match_is_returned_instead_of_a_second_application(
    client: APIClient, facts: dict[str, str]
) -> None:
    app = create(client, create_job(client)["id"])
    assert create(client, twin(app, title="Renamed"), expect=200)["id"] == app["id"]
    assert JobApplication.objects.count() == 1
    assert get(client, app["id"])["duplicate"]["level"] == "none"


# Conflicts and observability ----------------------------------------------------------------------


class _PgError(Exception):
    def __init__(self, sqlstate: str) -> None:
        self.sqlstate = sqlstate


def _wrapped(sqlstate: str) -> OperationalError:
    error = OperationalError("synthetic")
    error.__cause__ = _PgError(sqlstate)
    return error


@pytest.mark.parametrize("error", [IntegrityError("x"), _wrapped("40P01"), _wrapped("40001")])
def test_database_conflicts_answer_409(error: Exception) -> None:
    response = api_exception_handler(error, {})
    assert response is not None
    assert (response.status_code, response.data["error"]["code"]) == (409, "conflict")
    assert AuditLog.objects.filter(action="concurrency.conflict").count() == 1
    busy = api_exception_handler(OperationalError("database is locked"), {})
    assert busy is not None
    assert busy.status_code == 503


def test_events_are_logged_and_carry_no_personal_content(
    client: APIClient,
    user: User,
    facts: dict[str, str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secrets = {
        "ANSWER": "ZZSECRET-answer-text",
        "LETTER": "ZZSECRET-letter-text",
        "NOTE": "ZZSECRET-user-note",
        "REFERENCE": "ZZSECRET-reference",
        "CRASH": "ZZSECRET-exception-text",
        "PHONE": "+91 90000 00000",
        "EMAIL": user.email,
    }
    caplog.set_level(logging.DEBUG)
    app = prepared(client)
    question = next(q for q in app["questions"] if q["key"] == "work_authorization")
    answers = [{"question_id": question["id"], "text": secrets["ANSWER"], "confirm": True}]
    app = act(client, app["id"], "answers", {"answers": answers})
    app = act(client, app["id"], "cover-letter", {"text": app["cover_letter"]["text"] + secrets["LETTER"]})
    client.patch(f"{APPS}{app['id']}/", {"user_notes": secrets["NOTE"]}, format="json")
    act(client, app["id"], "cover-letter", {"regenerate": True})
    app = get(client, app["id"])
    act(client, app["id"], "approve", {"checksum": app["review_checksum"]})
    expire(app)
    get(client, app["id"])
    report(client, app, confirmation_reference=secrets["REFERENCE"], already_submitted=True)
    report(client, app, 409, confirmation_reference="different")

    other = create(client, create_job(client, title="Other Developer", apply_url="https://example.com/jobs/2")["id"])

    def crash(*args: Any, **kwargs: Any) -> Any:
        raise ValueError(secrets["CRASH"])

    monkeypatch.setattr(preparation, "prepare_resume_and_answers", crash)
    act(client, other["id"], "prepare")
    act(client, other["id"], "prepare")

    events = {r.msg for r in caplog.records if r.name == "careerpilot.events"}
    assert {
        "applications.approval_expired",
        "applications.submission_unreconcilable",
        "applications.preparation_failed_repeatedly",
    } <= events
    logged = "\n".join(json.dumps(vars(r), default=str) + r.getMessage() for r in caplog.records)
    audited = json.dumps(list(AuditLog.objects.values("action", "metadata", "target_id")), default=str)
    for name, secret in secrets.items():
        assert secret not in audited, name
        assert secret not in logged, name
    assert AuditLog.objects.filter(action="applications.preparation_failed_repeatedly").exists()
    assert all(a.request_id for a in AuditLog.objects.filter(action="applications.submission_unreconcilable"))
