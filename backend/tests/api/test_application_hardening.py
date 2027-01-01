"""Preparation leases, listing removal and merge, and the status security rules.

SQLite cannot run two writers at once, so races are driven by deterministic interleaving: a hook
runs the competing action at a chosen point inside the first one.
"""

# ruff: noqa: F811 - pytest fixtures imported from test_applications are used as argument names
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.agents.tools import PERMISSIONS, TOOLS, ToolBox
from apps.applications import preparation, services, state, tasks, transitions, urls
from apps.applications.models import (
    ApplicationApproval,
    ApplicationSubmissionAttempt,
    JobApplication,
)
from apps.audit.models import AuditLog
from apps.core.exceptions import DomainError
from apps.jobs.models import JobDeduplicationRecord, JobListing
from tests.api.test_applications import (  # noqa: F401 - fixtures
    APPS,
    act,
    approved,
    create,
    create_job,
    facts,
    get,
    prepared,
    question,
    transport,
)


def past() -> Any:
    return timezone.now() - timedelta(seconds=1)


def row(app: dict[str, Any]) -> JobApplication:
    return JobApplication.objects.get(pk=app["id"])


def stuck(user: User, client: APIClient, **changes: Any) -> dict[str, Any]:
    """A preparation whose worker died: claimed, never run, lease expired."""
    app = create(client, create_job(client)["id"])
    preparation.begin(user, app["id"])
    JobApplication.objects.filter(pk=app["id"]).update(preparation_lease_expires_at=past(), **changes)
    return app


def once(monkeypatch: pytest.MonkeyPatch, module: Any, name: str, hook: Callable[[], None]) -> None:
    """Run ``hook`` once, just before the next call of ``module.name``."""
    real = getattr(module, name)
    done: list[bool] = []

    def wrapper(*args: Any, **kwargs: Any) -> Any:
        if not done:
            done.append(True)
            hook()
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, wrapper)


def code(call: Callable[[], Any]) -> str:
    with pytest.raises(DomainError) as caught:
        call()
    return str(caught.value.error_code)


# Preparation recovery --------------------------------------------------------------------------


def test_beat_restarts_a_stale_preparation(client: APIClient, user: User, facts: dict[str, str]) -> None:
    entry = settings.CELERY_BEAT_SCHEDULE["recover-stale-preparations"]
    assert entry["task"] == tasks.recover_stale_preparations.name
    app = stuck(user, client)
    assert tasks.recover_stale_preparations() == 1
    current = row(app)
    assert (current.status, current.preparation_attempts, current.preparation_token) == ("awaiting_approval", 2, "")
    assert current.history.filter(previous_status="preparing", new_status="preparing").count() == 1
    assert tasks.recover_stale_preparations() == 0


def test_reading_an_application_recovers_it(client: APIClient, user: User, facts: dict[str, str]) -> None:
    app = get(client, stuck(user, client)["id"])
    assert app["status"] == "awaiting_approval"
    assert app["preparation"] == {"stale": False, "attempts": 2, "last_error": ""}


def test_attempts_are_bounded_and_a_user_retry_starts_over(
    client: APIClient, user: User, facts: dict[str, str]
) -> None:
    app = stuck(user, client, preparation_attempts=settings.APPLICATION_PREPARATION_MAX_ATTEMPTS)
    failed = get(client, app["id"])
    assert failed["status"] == "failed"
    assert "stopped before finishing" in failed["preparation"]["last_error"]
    assert failed["history"][-1]["new_status"] == "failed"
    again = act(client, app["id"], "prepare")
    assert (again["status"], again["preparation"]["attempts"]) == ("awaiting_approval", 1)


def test_a_live_lease_blocks_a_second_preparation(client: APIClient, user: User, facts: dict[str, str]) -> None:
    app = create(client, create_job(client)["id"])
    first = preparation.begin(user, app["id"])
    assert code(lambda: preparation.begin(user, app["id"])) == "invalid_transition"
    box = ToolBox(user=user, workflow=None, granted=set(PERMISSIONS))
    job_id = app["job_id"]
    skipped = box.call("applications.prepare", job_id=job_id, criteria={}, use_tailoring=True)
    assert "already being prepared" in skipped["skipped"]
    assert tasks.recover_stale_preparations() == 0
    assert row(app).preparation_token == first.preparation_token


def test_a_redelivered_message_claims_nothing(client: APIClient, user: User, facts: dict[str, str]) -> None:
    app = create(client, create_job(client)["id"])
    token = preparation.begin(user, app["id"]).preparation_token
    assert preparation.claim(str(user.pk), app["id"], token) is not None
    assert preparation.claim(str(user.pk), app["id"], token) is None


def test_a_late_worker_cannot_overwrite_a_newer_result(
    client: APIClient, user: User, facts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create(client, create_job(client)["id"])

    def replaced() -> None:  # the first worker stalls; its lease expires and another one finishes
        JobApplication.objects.filter(pk=app["id"]).update(preparation_lease_expires_at=past())
        assert preparation.recover_stale() == 1
        monkeypatch.setattr(preparation, "_attach_resume", fails)

    def fails(*args: Any, **kwargs: Any) -> None:
        raise DomainError("old", "Error from the old worker.")

    once(monkeypatch, preparation, "_attach_resume", replaced)
    result = act(client, app["id"], "prepare")
    assert (result["status"], result["preparation"]["last_error"]) == ("awaiting_approval", "")
    assert result["resume"]
    assert result["cover_letter"]["version"] == 1


def test_a_worker_cannot_revive_a_withdrawn_application(
    client: APIClient, user: User, facts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create(client, create_job(client)["id"])
    once(monkeypatch, preparation, "_draft_letter", lambda: services.withdraw(user, app["id"]))
    result = act(client, app["id"], "prepare")
    assert (result["status"], result["cover_letter"]) == ("withdrawn", None)


def test_preparing_again_keeps_user_content_and_drops_the_approval(
    client: APIClient, user: User, facts: dict[str, str]
) -> None:
    app = prepared(client)
    phone = question(app, "phone")["id"]
    act(client, app["id"], "answers", {"answers": [{"question_id": phone, "text": "+91 95555 55555"}]})
    text = app["cover_letter"]["text"] + "\n\nThank you."
    edited = act(client, app["id"], "cover-letter", {"text": text})
    act(client, app["id"], "approve", {"checksum": edited["review_checksum"]})
    preparation.begin(user, app["id"])
    JobApplication.objects.filter(pk=app["id"]).update(preparation_lease_expires_at=past())
    again = get(client, app["id"])
    assert again["status"] == "awaiting_approval"
    assert question(again, "phone")["answer"]["text"] == "+91 95555 55555"
    assert (again["cover_letter"]["text"], again["cover_letter"]["source"]) == (text, "user")
    assert again["approval_state"]["status"] == "invalidated"
    assert again["approval_state"]["reason"]


# Listings --------------------------------------------------------------------------------------


def remove_listing(app: dict[str, Any]) -> None:
    JobListing.objects.get(pk=app["job_id"]).delete()


def copy_listing(job_id: str, **changes: Any) -> JobListing:
    job = JobListing.objects.get(pk=job_id)
    job.pk = None
    job._state.adding = True
    for name, value in changes.items():
        setattr(job, name, value)
    job.save()
    return job


def test_a_removed_listing_leaves_the_application(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    assert app["listing"]["state"] != "unavailable"
    remove_listing(app)
    after = get(client, app["id"])
    assert (after["job_id"], after["job_title"]) == (None, app["job_title"])
    assert (after["listing"]["state"], after["listing"]["job_id"], after["listing"]["candidates"]) == (
        "unavailable",
        None,
        [],
    )
    assert "relink" not in after["allowed_actions"]


def test_relink_needs_verified_identity(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    unrelated = create_job(client, title="Data Analyst", apply_url="https://example.com/jobs/other")
    # The same generic URL for another role, and the same role at another URL.
    same_url = copy_listing(app["job_id"], title="QA Engineer")
    same_role = copy_listing(app["job_id"], canonical_url="https://example.com/jobs/9", source_url="", apply_url="")
    same = copy_listing(app["job_id"])
    remove_listing(app)
    for job_id in (unrelated["id"], str(same_url.pk), str(same_role.pk)):
        error = act(client, app["id"], "relink", {"job_id": job_id}, expect=409)
        assert error["error"]["code"] == "listing_mismatch"
    before = get(client, app["id"])
    assert "relink" in before["allowed_actions"]
    assert [c["job_id"] for c in before["listing"]["candidates"]] == [str(same.pk)]
    after = act(client, app["id"], "relink", {"job_id": str(same.pk)})
    assert after["listing"]["job_id"] == str(same.pk)
    assert after["approval_state"]["status"] == "invalidated"
    assert after["status"] != "approved"
    assert "mark_submitted" not in after["allowed_actions"]


def test_a_different_ats_id_is_not_the_same_job(client: APIClient, facts: dict[str, str]) -> None:
    app = create(client, create_job(client, apply_url="https://boards.greenhouse.io/acme/jobs/111")["id"])
    other = create_job(client, apply_url="https://boards.greenhouse.io/acme/jobs/222")
    remove_listing(app)
    error = act(client, app["id"], "relink", {"job_id": other["id"]}, expect=409)
    assert error["error"]["code"] == "listing_mismatch"


def test_rediscovery_relinks_and_prevents_a_duplicate(client: APIClient, facts: dict[str, str]) -> None:
    app = prepared(client)
    remove_listing(app)
    found = create_job(client)
    assert get(client, app["id"])["job_id"] == found["id"]
    assert create(client, found["id"], expect=200)["id"] == app["id"]
    assert JobApplication.objects.count() == 1


def test_a_submitted_application_is_never_relinked(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    act(client, app["id"], "mark-submitted", {"confirmation_reference": "ACK"})
    remove_listing(app)
    found = create_job(client)
    after = get(client, app["id"])
    assert (after["job_id"], after["status"], after["listing"]["candidates"]) == (None, "submitted", [])
    assert act(client, app["id"], "relink", {"job_id": found["id"]}, expect=409)
    assert create(client, found["id"], expect=409)["error"]["code"] == "already_applied"


@pytest.mark.parametrize("submitted", [False, True])
def test_a_confirmed_merge_moves_open_applications_only(
    client: APIClient, facts: dict[str, str], submitted: bool
) -> None:
    keep = create_job(client, apply_url="https://example.com/jobs/keep")
    app = approved(client, apply_url="https://example.com/jobs/removed")
    assert JobDeduplicationRecord.objects.filter(decision="pending").exists()
    if submitted:
        act(client, app["id"], "mark-submitted", {"confirmation_reference": "ACK"})
    body = {"other_id": app["job_id"], "decision": "duplicate"}
    response = client.post(f"/api/v1/jobs/{keep['id']}/duplicates/resolve/", body, format="json")
    assert response.status_code == 200, response.content
    after = get(client, app["id"])
    if submitted:
        assert (after["job_id"], after["status"]) == (None, "submitted")
        assert after["listing"]["state"] == "unavailable"
    else:
        assert after["job_id"] == keep["id"]
        assert after["approval_state"]["status"] == "invalidated"
        assert after["status"] != "approved"


# Status security -------------------------------------------------------------------------------


def test_every_endpoint_requires_the_owner(
    anon: APIClient, client: APIClient, other_client: APIClient, facts: dict[str, str]
) -> None:
    app = prepared(client)
    ids = {"application_id": app["id"], "question_id": app["questions"][0]["id"]}
    names = set()
    for pattern in urls.urlpatterns:
        route = str(pattern.pattern)
        path = APPS + re.sub(r"<uuid:(\w+)>", lambda m: ids[m.group(1)], route)
        view = pattern.callback.view_class  # type: ignore[attr-defined]
        for method in [m for m in ("get", "post", "patch", "delete") if hasattr(view, m)]:
            body = {"job_id": app["job_id"], "checksum": "x"}
            assert getattr(anon, method)(path, body, format="json").status_code == 401, (method, route)
            if "application_id" in route:
                assert getattr(other_client, method)(path, body, format="json").status_code == 404, (method, route)
        names.add(pattern.name)
    assert "application-relink" in names
    assert row(app).status == "awaiting_approval"


def test_the_api_cannot_set_protected_states(client: APIClient, facts: dict[str, str]) -> None:
    job = create_job(client)
    response = client.post(APPS, {"job_id": job["id"], "status": "approved"}, format="json")
    app = response.json()
    assert app["status"] == "shortlisted"
    body = {"status": "approved", "approved_at": "2030-01-01T00:00:00Z", "user_notes": "x"}
    assert client.patch(f"{APPS}{app['id']}/", body, format="json").json()["status"] == "shortlisted"
    for target in state.STATUSES:
        act(client, app["id"], "status", {"status": target, "note": "ref"}, expect=409)
    assert not ApplicationApproval.objects.exists()


def test_agents_have_no_approve_submit_or_revoke_tool() -> None:
    forbidden = re.compile(r"approve|approval\.|revoke|submit|relink|withdraw")
    assert not [name for name in [*TOOLS, *PERMISSIONS] if forbidden.search(name)]


def test_stale_and_bulk_writes_cannot_change_a_status(client: APIClient, user: User, facts: dict[str, str]) -> None:
    app = approved(client)
    stale = row(app)
    services.withdraw(user, app["id"])
    stale.user_notes = "written from an old copy"
    stale.save()
    assert row(app).status == "withdrawn"
    with pytest.raises(DomainError):
        transitions.transition(stale, state.SUBMISSION_UNCONFIRMED, source="user")
    assert row(app).status == "withdrawn"
    for write in (
        lambda: JobApplication.objects.update(status="submitted"),
        lambda: ApplicationApproval.objects.update(status="active"),
        lambda: row(app).approvals.update(status="active"),
        lambda: ApplicationSubmissionAttempt.objects.update(status="confirmed"),
        lambda: ApplicationApproval.objects.create(owner=user, application=stale),
    ):
        with pytest.raises(RuntimeError):
            write()
    approval = ApplicationApproval.objects.get()
    assert code(lambda: transitions.end_approval(approval, "active")) == "invalid_transition"
    assert code(lambda: transitions.end_approval(approval, "used")) == "conflict"


def test_every_transition_has_history_and_audit(client: APIClient, facts: dict[str, str]) -> None:
    app = approved(client)
    act(client, app["id"], "revoke-approval")
    current = get(client, app["id"])
    act(client, app["id"], "approve", {"checksum": current["review_checksum"]})
    act(client, app["id"], "mark-submitted")
    act(client, app["id"], "status", {"status": "submitted", "note": "ACK"})
    act(client, app["id"], "withdraw")
    history = list(row(app).history.all())
    assert [h.previous_status for h in history] == [None, *[h.new_status for h in history][:-1]]
    assert history[-1].new_status == row(app).status
    audited = AuditLog.objects.filter(action="applications.status_changed", target_id=app["id"])
    assert [(a.metadata["previous"], a.metadata["new"]) for a in audited.order_by("created_at")] == [
        (h.previous_status, h.new_status) for h in history
    ]
    actions = set(AuditLog.objects.values_list("action", flat=True))
    assert {"applications.approval_revoked", "applications.approval_used", "applications.submission_attempt"} <= actions


# Interleavings ---------------------------------------------------------------------------------


def test_an_edit_landing_before_approval_takes_the_lock_is_refused(
    client: APIClient, user: User, facts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = prepared(client)

    def edit() -> None:
        services.edit_cover_letter(user, app["id"], app["cover_letter"]["text"] + "\n\nThank you.")

    real = services.refresh
    done: list[bool] = []

    def refresh_then_edit(application: Any) -> Any:
        result = real(application)
        if not done:
            done.append(True)
            edit()
        return result

    monkeypatch.setattr(services, "refresh", refresh_then_edit)
    assert code(lambda: services.approve(user, app["id"], app["review_checksum"])) == "review_changed"
    assert not ApplicationApproval.objects.exists()


def test_a_change_just_before_reporting_submission_is_refused(
    client: APIClient, user: User, facts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = approved(client)
    real = services.refresh

    def refresh_then_change(application: Any) -> Any:
        result = real(application)
        row(app).answers.filter(question__key="phone").update(text="changed behind the approval")
        return result

    monkeypatch.setattr(services, "refresh", refresh_then_change)
    assert code(lambda: services.mark_submitted(user, app["id"], "X")) == "approval_required"
    assert not ApplicationSubmissionAttempt.objects.exists()


def test_every_package_edit_takes_the_application_lock(
    client: APIClient, facts: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    app = prepared(client)
    locked: list[bool] = []
    real = services.get_application

    def spy(user: Any, application_id: Any, *, lock: bool = False) -> JobApplication:
        locked.append(lock)
        return real(user, application_id, lock=lock)

    monkeypatch.setattr(services, "get_application", spy)
    added = {"label": "Notes?", "field_type": "text", "required": False}
    calls: list[tuple[str, Any]] = [
        ("answers", {"answers": []}),
        ("questions", added),
        ("cover-letter", {"text": app["cover_letter"]["text"]}),
        ("cover-letter", {"regenerate": True}),
    ]
    for action, body in calls:
        locked.clear()
        act(client, app["id"], action, body)
        assert True in locked, action

    resumes: list[Any] = []
    monkeypatch.setattr(services, "lock_applications_using", lambda **kw: resumes.append(kw))
    generation = app["resume"]["generation_id"]
    assert client.delete(f"/api/v1/resumes/generations/{generation}/").status_code == 204
    assert resumes


# Response fields and the browser-test command ---------------------------------------------------


def test_detail_fields(client: APIClient, facts: dict[str, str]) -> None:
    app = prepared(client)
    assert app["approval_state"] == {"status": "none", "approved_at": None, "expires_at": None, "reason": ""}
    assert set(app["listing"]) == {"state", "job_id", "last_verified_at", "posted_at", "message", "candidates"}
    documents = {c["key"]: c["document"] for c in app["quality"]["checks"]}
    assert (documents["resume"], documents["required_answers"], documents["job_open"]) == ("resume", "answers", "job")
    assert set(documents.values()) <= {"resume", "cover_letter", "answers", "job", "application"}
    JobListing.objects.update(status="closed")
    assert get(client, app["id"])["listing"]["state"] == "closed"


def test_expire_command_only_in_e2e_mode(client: APIClient, facts: dict[str, str], settings: Any) -> None:
    app = approved(client)
    assert settings.E2E_TESTING is False
    with pytest.raises(CommandError, match="E2E_TESTING"):
        call_command("e2e_expire_approval", app["id"])
    assert get(client, app["id"])["status"] == "approved"
    settings.E2E_TESTING = True
    call_command("e2e_expire_approval", app["id"])
    after = get(client, app["id"])
    assert (after["status"], after["approval_state"]["status"]) == ("awaiting_approval", "expired")
    with pytest.raises(CommandError, match="no active approval"):
        call_command("e2e_expire_approval", app["id"])
