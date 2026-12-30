from __future__ import annotations

import json
from typing import Any

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.profiles.models import VerifiedProfessionalFact
from apps.resumes.models import ResumeVersion
from tests.api.conftest import PASSWORD
from tests.api.test_resumes import fixture_bytes


def upload(client: APIClient) -> dict[str, Any]:
    file = SimpleUploadedFile("resume.txt", fixture_bytes())
    return client.post("/api/v1/resumes/upload/", {"file": file}, format="multipart").json()


# --------------------------------------------------------------------------- isolation (Scenario K)


@pytest.fixture
def victim_objects(other_client: APIClient) -> dict[str, str]:
    body = upload(other_client)
    fact = other_client.get("/api/v1/profile/facts/").json()["results"][0]["id"]
    search = other_client.post(
        "/api/v1/profile/search-profiles/", {"name": "Mine", "target_titles": ["SDE"]}, format="json"
    ).json()["id"]
    company = other_client.post("/api/v1/profile/companies/", {"kind": "target", "name": "Acme"}, format="json").json()[
        "id"
    ]
    export = other_client.post("/api/v1/account/exports/").json()["id"]
    return {
        "resume": body["resume"],
        "version": body["id"],
        "fact": fact,
        "search": search,
        "company": company,
        "export": export,
    }


def test_users_cannot_read_or_modify_each_others_data(client: APIClient, victim_objects: dict[str, str]) -> None:
    v = victim_objects
    attempts = [
        ("get", f"/api/v1/resumes/{v['resume']}/"),
        ("patch", f"/api/v1/resumes/{v['resume']}/"),
        ("delete", f"/api/v1/resumes/{v['resume']}/"),
        ("get", f"/api/v1/resumes/versions/{v['version']}/"),
        ("get", f"/api/v1/resumes/versions/{v['version']}/file/"),
        ("post", f"/api/v1/resumes/versions/{v['version']}/extract/"),
        ("get", f"/api/v1/profile/facts/{v['fact']}/"),
        ("patch", f"/api/v1/profile/facts/{v['fact']}/"),
        ("delete", f"/api/v1/profile/facts/{v['fact']}/"),
        ("get", f"/api/v1/profile/search-profiles/{v['search']}/"),
        ("patch", f"/api/v1/profile/search-profiles/{v['search']}/"),
        ("delete", f"/api/v1/profile/search-profiles/{v['search']}/"),
        ("delete", f"/api/v1/profile/companies/{v['company']}/"),
        ("get", f"/api/v1/account/exports/{v['export']}/download/"),
    ]
    for method, path in attempts:
        response = getattr(client, method)(
            path, {"payload": {}, "title": "x"} if method == "patch" else None, format="json"
        )
        assert response.status_code == 404, (method, path, response.status_code)

    assert client.get("/api/v1/resumes/").json() == []
    assert client.get("/api/v1/profile/facts/").json()["count"] == 0
    assert client.get("/api/v1/profile/search-profiles/").json()["count"] == 0
    assert client.get("/api/v1/profile/companies/").json()["count"] == 0
    assert client.get("/api/v1/account/exports/").json() == []
    assert ResumeVersion.objects.filter(pk=v["version"]).exists()


def test_uploading_to_another_users_resume_is_refused(client: APIClient, victim_objects: dict[str, str]) -> None:
    file = SimpleUploadedFile("x.txt", fixture_bytes("experienced_backend.txt"))
    response = client.post(
        "/api/v1/resumes/upload/", {"file": file, "resume_id": victim_objects["resume"]}, format="multipart"
    )
    assert response.status_code == 404


# --------------------------------------------------------------------------- consent, export, deletion (Scenario M)


def test_withdrawing_resume_consent_blocks_uploads(client: APIClient) -> None:
    response = client.post(
        "/api/v1/account/consents/", {"purpose": "resume_processing", "granted": False}, format="json"
    )
    assert response.status_code == 200
    active = [c for c in response.json() if c["purpose"] == "resume_processing" and c["withdrawn_at"] is None]
    assert active == []
    assert (
        client.post(
            "/api/v1/resumes/upload/", {"file": SimpleUploadedFile("r.txt", fixture_bytes())}, format="multipart"
        ).status_code
        == 403
    )
    client.post("/api/v1/account/consents/", {"purpose": "resume_processing", "granted": True}, format="json")
    assert upload(client)["extraction_status"] == "completed"


def test_terms_consent_cannot_be_withdrawn_without_deleting_account(client: APIClient) -> None:
    response = client.post(
        "/api/v1/account/consents/", {"purpose": "terms_and_privacy", "granted": False}, format="json"
    )
    assert response.status_code == 400


def test_data_export_contains_user_data_but_no_secrets(client: APIClient, user: User) -> None:
    upload(client)
    export = client.post("/api/v1/account/exports/")
    assert export.status_code == 202
    assert export.json()["status"] == "completed"
    download = client.get(f"/api/v1/account/exports/{export.json()['id']}/download/")
    assert download.status_code == 200
    data = json.loads(b"".join(download.streaming_content))
    assert data["account"]["email"] == user.email
    assert len(data["professional_facts"]) == VerifiedProfessionalFact.objects.filter(owner=user).count()
    assert data["resume_versions"][0]["extracted_text"].startswith("Aarav Mehta")
    raw = json.dumps(data)
    assert user.password not in raw
    assert "password" not in data["account"]


def test_account_deletion_requires_password_and_removes_everything(client: APIClient, user: User) -> None:
    body = upload(client)
    key = ResumeVersion.objects.get(pk=body["id"]).storage_key
    client.post("/api/v1/account/exports/")

    wrong = client.post("/api/v1/account/delete/", {"password": "nope-nope-nope"}, format="json")
    assert wrong.status_code == 403

    assert client.post("/api/v1/account/delete/", {"password": PASSWORD}, format="json").status_code == 204
    assert not User.objects.filter(pk=user.pk).exists()
    assert not VerifiedProfessionalFact.objects.filter(owner_id=user.pk).exists()
    assert not ResumeVersion.objects.filter(owner_id=user.pk).exists()
    assert not default_storage.exists(key)
    export_dir = f"users/{user.pk}/exports"
    assert not default_storage.exists(export_dir) or default_storage.listdir(export_dir)[1] == []
    remaining = AuditLog.objects.filter(actor_ref=user.pk)
    assert remaining.filter(action="privacy.account_deletion_completed").exists()
    assert all(entry.actor_id is None for entry in remaining)
    assert client.get("/api/v1/auth/me/").status_code == 401


def test_audit_log_lists_only_own_events(client: APIClient, other_client: APIClient) -> None:
    theirs = upload(other_client)["id"]
    mine = upload(client)["id"]
    events = client.get("/api/v1/account/audit-log/").json()["results"]
    targets = {e["target_id"] for e in events}
    assert "resume.uploaded" in [e["action"] for e in events]
    assert mine in targets
    assert theirs not in targets
