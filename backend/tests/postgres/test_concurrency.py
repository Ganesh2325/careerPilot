"""Overlapping transactions on the application workflow. Every scenario asserts that the second caller
really waited for the first (or, where nothing may block, says so)."""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.db import connections, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.applications import checks, listing, preparation, services, state, transitions
from apps.applications.models import (
    ApplicationApproval,
    ApplicationStatusHistory,
    ApplicationSubmissionAttempt,
    ApprovalStatus,
    JobApplication,
)
from apps.audit.models import AuditLog
from apps.core.db import retry_on_conflict
from apps.jobs import services as job_services
from apps.jobs.models import JobListing
from tests.api.test_applications import act, approved, create, create_job, get, prepared

pytestmark = pytest.mark.usefixtures("facts")


def row(app: dict[str, Any]) -> JobApplication:
    return JobApplication.objects.get(pk=app["id"])


def assert_history_matches(app: dict[str, Any]) -> None:
    """History is one unbroken chain ending at the stored status, and the audit rows say the same."""
    history = list(ApplicationStatusHistory.objects.filter(application_id=app["id"]).order_by("created_at"))
    assert [h.previous_status for h in history] == [None, *[h.new_status for h in history][:-1]]
    assert history[-1].new_status == row(app).status
    audited = AuditLog.objects.filter(action="applications.status_changed", target_id=app["id"])
    assert [(a.metadata["previous"], a.metadata["new"]) for a in audited.order_by("created_at")] == [
        (h.previous_status, h.new_status) for h in history
    ]


def test_two_approvals(user: User, client: APIClient, race: Any) -> None:
    app = prepared(client)

    def approve() -> str:
        return services.approve(user, app["id"], app["review_checksum"]).status

    result = race(approve, approve, pause=(transitions, "create_approval"))
    assert result.blocked
    assert (result.first.value, result.second.value) == (state.APPROVED, state.APPROVED)
    assert ApplicationApproval.objects.count() == 1
    assert_history_matches(app)


def _letter(app: dict[str, Any]) -> str:
    return app["cover_letter"]["text"] + "\n\nThank you."


def _answers(app: dict[str, Any]) -> list[dict[str, Any]]:
    question = next(q for q in app["questions"] if q["key"] == "phone")
    return [{"question_id": question["id"], "text": "+91 91111 11111", "confirm": True}]


def _edit(kind: str, user: User, app: dict[str, Any]) -> Any:
    if kind == "document":
        return lambda: services.edit_cover_letter(user, app["id"], _letter(app))
    answers = _answers(app)
    answers[0]["question_id"] = uuid.UUID(answers[0]["question_id"])
    return lambda: services.save_answers(user, app["id"], answers)


@pytest.mark.parametrize("kind", ["document", "answer"])
def test_an_edit_that_holds_the_lock_beats_the_approval(user: User, client: APIClient, race: Any, kind: str) -> None:
    app = prepared(client)
    result = race(
        _edit(kind, user, app),
        lambda: services.approve(user, app["id"], app["review_checksum"]),
        pause=(services, "record"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "review_changed")
    assert not ApplicationApproval.objects.exists()
    assert_history_matches(app)


@pytest.mark.parametrize("kind", ["document", "answer"])
def test_an_edit_after_the_approval_takes_the_lock_invalidates_it(
    user: User, client: APIClient, race: Any, kind: str
) -> None:
    app = prepared(client)
    result = race(
        lambda: services.approve(user, app["id"], app["review_checksum"]),
        _edit(kind, user, app),
        pause=(transitions, "create_approval"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")
    assert ApplicationApproval.objects.get().status == ApprovalStatus.INVALIDATED
    assert row(app).status != state.APPROVED
    assert_history_matches(app)


def test_two_preparation_workers(user: User, client: APIClient, race: Any) -> None:
    app = create(client, create_job(client)["id"])
    with transaction.atomic():  # queue a preparation without running it
        preparation.begin(user, app["id"])
    token = row(app).preparation_token

    def worker() -> Any:
        return preparation.claim(str(user.pk), app["id"], token)

    result = race(worker, worker, pause=(preparation, "_lease"))
    assert result.blocked
    assert result.first.value is not None
    assert (result.second.value, result.second.error) == (None, None)


def _expired_lease(user: User, client: APIClient) -> dict[str, Any]:
    app = create(client, create_job(client)["id"])
    preparation.begin(user, app["id"])
    JobApplication.objects.filter(pk=app["id"]).update(
        preparation_lease_expires_at=timezone.now() - timedelta(seconds=1)
    )
    return app


def test_two_recoveries_of_one_expired_lease(user: User, client: APIClient, race: Any, monkeypatch: Any) -> None:
    app = _expired_lease(user, client)
    monkeypatch.setattr(preparation, "_enqueue", lambda application: None)

    def recover() -> None:
        preparation.recover(row(app))

    result = race(recover, recover, pause=(preparation, "_lease"))
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")
    assert row(app).preparation_attempts == 2
    assert_history_matches(app)


def test_the_old_worker_cannot_write_while_recovery_replaces_it(
    user: User, client: APIClient, race: Any, monkeypatch: Any
) -> None:
    app = _expired_lease(user, client)
    old = row(app)
    monkeypatch.setattr(preparation, "_enqueue", lambda application: None)
    result = race(
        lambda: preparation.recover(row(app)),
        lambda: preparation.fail(old, "late failure from the old worker"),
        pause=(preparation, "_lease"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")
    current = row(app)
    assert current.status == state.PREPARING
    assert "late failure" not in current.preparation_error
    assert_history_matches(app)


def test_simultaneous_creation_for_one_vacancy(user: User, client: APIClient, race: Any) -> None:
    job = JobListing.objects.get(pk=create_job(client)["id"])
    twin = JobListing.objects.get(pk=job.pk)
    twin.pk, twin.title = None, "Same link, another record"
    twin._state.adding = True
    twin.save()

    result = race(
        lambda: services.create_application(user, job.pk),
        lambda: services.create_application(user, twin.pk),
        pause=(transitions, "create"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")
    assert (result.first.value[1], result.second.value[1]) == (True, False)
    assert result.first.value[0].pk == result.second.value[0].pk
    assert JobApplication.objects.count() == 1


def test_simultaneous_reports_with_one_idempotency_key(user: User, client: APIClient, race: Any) -> None:
    app = approved(client)

    def report() -> str:
        return services.mark_submitted(user, app["id"], "ACK").status

    result = race(report, report, pause=(transitions, "create_attempt"))
    assert result.blocked
    assert (result.first.value, result.second.value) == (state.SUBMITTED, state.SUBMITTED)
    attempt = ApplicationSubmissionAttempt.objects.get()
    assert attempt.idempotency_key == f"manual:{ApplicationApproval.objects.get().pk}"
    assert_history_matches(app)


def test_relink_against_withdraw(user: User, client: APIClient, race: Any) -> None:
    for order in ("relink first", "withdraw first"):
        url = f"https://example.com/jobs/{len(order)}"
        app = approved(client, apply_url=url)
        copy = JobListing.objects.get(pk=app["job_id"])
        JobListing.objects.get(pk=app["job_id"]).delete()
        copy.pk = None
        copy._state.adding = True
        copy.save()

        def relink(app: dict[str, Any] = app, job: Any = copy.pk) -> Any:
            return listing.relink(user, app["id"], job)

        def withdraw(app: dict[str, Any] = app) -> Any:
            return services.withdraw(user, app["id"])

        if order == "relink first":
            result = race(relink, withdraw, pause=(listing, "record"))
            assert (result.first.code, result.second.code) == ("ok", "ok")
        else:
            result = race(withdraw, relink, pause=(services, "change_status"))
            assert (result.first.code, result.second.code) == ("ok", "invalid_transition")
        assert result.blocked, order
        assert row(app).status == state.WITHDRAWN
        assert not ApplicationApproval.objects.filter(application_id=app["id"], status="active").exists()
        assert_history_matches(app)
        JobListing.objects.all().delete()
        JobApplication.objects.all().delete()


@pytest.mark.parametrize("other", ["report", "status"])
def test_revoke_against_report_or_status_update(user: User, client: APIClient, race: Any, other: str) -> None:
    app = approved(client)

    def second() -> Any:
        if other == "report":
            return services.mark_submitted(user, app["id"], "ACK")
        return services.update_status(user, app["id"], state.SUBMITTED, "ACK")

    result = race(lambda: services.revoke_approval(user, app["id"]), second, pause=(services, "close_approval"))
    assert result.blocked
    assert result.first.code == "ok"
    assert result.second.code == ("approval_required" if other == "report" else "invalid_transition")
    assert not ApplicationSubmissionAttempt.objects.exists()
    assert ApplicationApproval.objects.get().status == ApprovalStatus.REVOKED
    assert_history_matches(app)


def test_a_report_that_holds_the_lock_beats_the_revocation(user: User, client: APIClient, race: Any) -> None:
    app = approved(client)
    result = race(
        lambda: services.mark_submitted(user, app["id"], "ACK"),
        lambda: services.revoke_approval(user, app["id"]),
        pause=(transitions, "create_attempt"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "invalid_transition")
    assert ApplicationApproval.objects.get().status == ApprovalStatus.USED
    assert_history_matches(app)


def _close(job_id: str) -> int:
    return JobListing.objects.filter(pk=job_id).update(status="closed")


def test_the_job_closing_waits_for_an_approval_which_the_sweep_then_ends(
    user: User, client: APIClient, race: Any
) -> None:
    app = prepared(client)
    result = race(
        lambda: services.approve(user, app["id"], app["review_checksum"]),
        lambda: _close(app["job_id"]),
        pause=(transitions, "create_approval"),
    )
    assert result.blocked
    assert (result.first.code, result.second.value) == ("ok", 1)
    assert services.sync_approvals() == 1
    assert ApplicationApproval.objects.get().status == ApprovalStatus.INVALIDATED
    assert_history_matches(app)


def test_an_approval_waits_for_a_closing_job_and_then_refuses(user: User, client: APIClient, race: Any) -> None:
    app = prepared(client)

    def close() -> None:
        with transaction.atomic():
            _close(app["job_id"])
            checks.timezone.now()  # the pause point, with the listing row still locked

    result = race(close, lambda: services.approve(user, app["id"], app["review_checksum"]),
                  pause=(checks.timezone, "now"))  # fmt: skip
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "quality_blocked")
    assert not ApplicationApproval.objects.exists()
    assert_history_matches(app)


def test_a_merge_and_an_approval_do_not_deadlock(user: User, client: APIClient, race: Any) -> None:
    keep = create_job(client, apply_url="https://example.com/jobs/keep")
    app = prepared(client, apply_url="https://example.com/jobs/removed")

    result = race(
        lambda: services.approve(user, app["id"], app["review_checksum"]),
        lambda: job_services.resolve_duplicate(user, keep["id"], other_id=app["job_id"], decision="duplicate"),
        pause=(transitions, "create_approval"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")
    assert get(client, app["id"])["job_id"] == keep["id"]
    assert_history_matches(app)


def test_two_confirm_separate_calls_store_one_pair(user: User, client: APIClient, race: Any) -> None:
    first = create(client, create_job(client, apply_url="https://example.com/a")["id"])
    second = create(
        client, create_job(client, apply_url="https://example.com/b", description_text="Another team.")["id"]
    )
    result = race(
        lambda: services.confirm_separate(user, first["id"]),
        lambda: services.confirm_separate(user, second["id"]),
        pause=(services, "record"),
    )
    assert result.blocked
    assert (result.first.code, result.second.code) == ("ok", "ok")


def test_a_rolled_back_transition_leaves_no_history_or_audit(user: User, client: APIClient, monkeypatch: Any) -> None:
    app = prepared(client)
    history = ApplicationStatusHistory.objects.count()
    audit = AuditLog.objects.count()

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("synthetic failure after the status change")

    monkeypatch.setattr(services, "record", boom)
    with pytest.raises(RuntimeError):
        services.approve(user, app["id"], app["review_checksum"])
    assert (row(app).status, ApplicationApproval.objects.count()) == (state.AWAITING_APPROVAL, 0)
    assert (ApplicationStatusHistory.objects.count(), AuditLog.objects.count()) == (history, audit)


def test_a_lost_compare_and_set_writes_nothing(user: User, client: APIClient) -> None:
    app = approved(client)
    stale = row(app)
    act(client, app["id"], "withdraw")
    history = ApplicationStatusHistory.objects.count()
    result = _outcome(lambda: services.change_status(stale, state.PREPARED, source="user"))
    assert result == "conflict"
    assert ApplicationStatusHistory.objects.count() == history
    assert_history_matches(app)


def _outcome(call: Any) -> str:
    try:
        call()
    except Exception as exc:
        return str(getattr(exc, "error_code", type(exc).__name__))
    return "ok"


def test_a_real_deadlock_is_retried(user: User, client: APIClient, monkeypatch: Any) -> None:
    ids = [
        create(client, create_job(client, title=f"Developer {n}", apply_url=f"https://example.com/d/{n}")["id"])["id"]
        for n in (1, 2)
    ]
    both_hold_one = threading.Barrier(2, timeout=20)
    runs: list[str] = []
    errors: list[BaseException] = []

    @retry_on_conflict
    def lock_both(first: str, second: str) -> None:
        with transaction.atomic():
            services.get_application(user, first, lock=True)
            attempt = runs.count(first)
            runs.append(first)
            if attempt == 0:
                both_hold_one.wait()
            services.get_application(user, second, lock=True)

    def run(first: str, second: str) -> None:
        try:
            lock_both(first, second)
        except BaseException as exc:
            errors.append(exc)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=run, args=pair) for pair in (ids, ids[::-1])]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not errors
    assert len(runs) == 3  # PostgreSQL aborted one, which ran again
