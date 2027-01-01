from __future__ import annotations

import re

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from tests.api.conftest import PASSWORD
from tests.api.test_resumes import fixture_bytes


def test_new_user_dashboard_shows_next_actions_and_untracked_metrics(make_user) -> None:  # type: ignore[no-untyped-def]
    from tests.api.conftest import client_for

    client = client_for(make_user(verified=False))
    summary = client.get("/api/v1/dashboard/summary/").json()
    codes = [a["code"] for a in summary["next_actions"]]
    assert codes == ["verify_email", "upload_resume", "set_preferences", "finish_onboarding"]
    assert summary["pipeline"]["jobs_discovered"] == {"value": 0, "tracked": True}
    assert summary["pipeline"]["shortlisted"] == {"value": 0, "tracked": True}
    assert summary["pipeline"]["relevant_opportunities"] == {"value": 0, "tracked": True}
    assert summary["pipeline"]["applications_prepared"] == {"value": 0, "tracked": True}
    assert summary["pipeline"]["upcoming_follow_ups"] == {"value": None, "tracked": False}
    assert summary["resumes"] == {"count": 0, "latest_extraction_status": None, "tailored": 0}


def test_health_endpoints(anon: APIClient) -> None:
    assert anon.get("/api/v1/health/live/").json() == {"status": "ok"}
    ready = anon.get("/api/v1/health/ready/")
    assert ready.status_code == 200
    checks = ready.json()["checks"]
    assert {name: c["status"] for name, c in checks.items()} == {
        "database": "ok",
        "cache": "ok",
        "object_storage": "ok",
        "task_queue": "ok",
        "ai_provider": "not_configured",
    }


def test_openapi_schema_is_generated(anon: APIClient) -> None:
    response = anon.get("/api/v1/schema/", HTTP_ACCEPT="application/vnd.oai.openapi+json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    for path in ("/api/v1/auth/login/", "/api/v1/resumes/upload/", "/api/v1/profile/facts/review/"):
        assert path in paths


def test_request_id_is_returned(anon: APIClient) -> None:
    assert len(anon.get("/api/v1/health/live/")["X-Request-ID"]) == 32
    echoed = anon.get("/api/v1/health/live/", HTTP_X_REQUEST_ID="trace-abc-12345")
    assert echoed["X-Request-ID"] == "trace-abc-12345"
    assert anon.get("/api/v1/health/live/", HTTP_X_REQUEST_ID="bad id!")["X-Request-ID"] != "bad id!"


def test_scenario_a_new_user_end_to_end(anon: APIClient) -> None:
    """Register, verify, sign in, upload, review the extracted profile, set preferences, finish onboarding."""
    consents = ["terms_and_privacy", "resume_processing"]
    body = {"email": "aarav@example.com", "password": PASSWORD, "full_name": "Aarav Mehta", "consents": consents}
    assert anon.post("/api/v1/auth/register/", body, format="json").status_code == 202
    uid, token = re.search(r"uid=([^&\s]+)&token=(\S+)", mail.outbox[0].body).groups()  # type: ignore[union-attr]
    assert anon.post("/api/v1/auth/verify-email/", {"uid": uid, "token": token}, format="json").status_code == 200

    access = anon.post("/api/v1/auth/login/", {"email": "aarav@example.com", "password": PASSWORD}, format="json")
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access.json()['access']}")

    client.patch(
        "/api/v1/profile/",
        {"headline": "Backend developer", "location": "Pune", "phone": "+91 90000 00000"},
        format="json",
    )
    client.patch("/api/v1/profile/onboarding/", {"step": 2}, format="json")
    file = SimpleUploadedFile("aarav.txt", fixture_bytes())
    uploaded = client.post("/api/v1/resumes/upload/", {"file": file}, format="multipart").json()
    assert uploaded["extraction_status"] == "completed"

    pending = client.get("/api/v1/profile/facts/", {"status": "unverified", "page_size": 100}).json()["results"]
    review = client.post("/api/v1/profile/facts/review/", {"verify": [f["id"] for f in pending]}, format="json").json()
    assert review["verified"] == len(pending)
    assert review["needs_edit"] == {}

    search = client.post(
        "/api/v1/profile/search-profiles/",
        {
            "name": "Full Stack",
            "target_titles": ["Full Stack Developer", "Backend Developer"],
            "locations": ["Pune", "Bengaluru"],
            "work_modes": ["remote", "hybrid"],
            "experience_levels": ["fresher"],
            "required_skills": ["Java", "Python"],
            "employment_types": ["full_time"],
            "industries": ["Software"],
        },
        format="json",
    )
    assert search.status_code == 201
    client.patch("/api/v1/profile/onboarding/", {"completed": True}, format="json")

    summary = client.get("/api/v1/dashboard/summary/").json()
    # Preferences are set but no jobs exist yet, so the only remaining step is the first search.
    assert summary["next_actions"] == [
        {"code": "run_job_search", "title": "Run your first job search", "href": "/jobs"}
    ]
    assert summary["facts"]["verified"] == len(pending)
    assert summary["facts"]["unverified"] == 0
    assert summary["profile"]["onboarding_completed"] is True
    assert summary["profile"]["experience_level"] == "fresher"
    labels = [a["label"] for a in summary["recent_activity"]]
    assert "Resume analyzed" in labels
    assert "Profile items reviewed" in labels
