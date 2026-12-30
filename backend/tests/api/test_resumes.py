from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.profiles.models import FactStatus, VerifiedProfessionalFact
from apps.resumes import services as resume_services
from apps.resumes.models import ExtractionStatus, Resume, ResumeVersion
from apps.resumes.scanning import ScanResult, ScanUnavailable, parse_reply
from tests.helpers.pdf import build_pdf

FIXTURES = Path(__file__).parent.parent / "fixtures" / "resumes"


def fixture_bytes(name: str = "fresher_fullstack.txt") -> bytes:
    return (FIXTURES / name).read_bytes()


def upload(client: APIClient, data: bytes | None = None, name: str = "resume.txt", **extra):  # type: ignore[no-untyped-def]
    file = SimpleUploadedFile(name, fixture_bytes() if data is None else data)
    return client.post("/api/v1/resumes/upload/", {"file": file, **extra}, format="multipart")


def test_upload_stores_original_and_extracts_unverified_facts(client: APIClient, user: User) -> None:
    response = upload(client)
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["extraction_status"] == "completed"
    assert body["duplicate"] is False
    assert body["scan_status"] == "scan_skipped"

    version = ResumeVersion.objects.get(pk=body["id"])
    assert version.storage_key.startswith(f"users/{user.pk}/resumes/")
    assert "fresher" not in version.storage_key  # random key, not the user's filename
    with default_storage.open(version.storage_key, "rb") as handle:
        assert handle.read() == fixture_bytes()

    facts = VerifiedProfessionalFact.objects.filter(owner=user)
    assert facts.count() == body["facts_imported"] > 20
    assert set(facts.values_list("status", flat=True)) == {FactStatus.UNVERIFIED}
    skill = facts.get(fact_type="skill", payload__name="Spring Boot")
    assert skill.source_span == {"section": "skills", "start_line": 10, "end_line": 10}
    assert Resume.objects.get(owner=user).is_master is True


def test_version_detail_includes_text_and_structured_result(client: APIClient) -> None:
    version_id = upload(client).json()["id"]
    detail = client.get(f"/api/v1/resumes/versions/{version_id}/").json()
    assert detail["extracted_text"].startswith("Aarav Mehta")
    assert detail["extraction_result"]["contact"]["email"]["value"] == "aarav.mehta@example.com"


def test_same_file_twice_is_idempotent(client: APIClient) -> None:
    first = upload(client).json()
    second = upload(client)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True
    assert second.json()["id"] == first["id"]
    assert ResumeVersion.objects.count() == 1


def test_upload_requires_resume_processing_consent(make_user) -> None:  # type: ignore[no-untyped-def]
    from tests.api.conftest import client_for

    no_consent = client_for(make_user(consents=("terms_and_privacy",)))
    response = upload(no_consent)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "consent_required"


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b"%PDF-1.4 fake", "resume.docx", "type_mismatch"),
        (b"MZ\x90\x00" + bytes(range(256)), "resume.txt", "unrecognized_content"),
        (b"hello", "resume.exe", "unsupported_type"),
    ],
)
def test_invalid_files_are_rejected_and_not_stored(client: APIClient, data: bytes, name: str, code: str) -> None:
    response = upload(client, data, name)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == code
    assert not ResumeVersion.objects.exists()


def test_oversized_upload_is_rejected(client: APIClient, settings) -> None:  # type: ignore[no-untyped-def]
    settings.RESUME_MAX_UPLOAD_BYTES = 100
    response = upload(client)
    assert response.status_code == 413


def test_malware_is_blocked(client: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resume_services, "scan_bytes", lambda data: ScanResult("infected", "Eicar-Test"))
    response = upload(client)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "malware_detected"
    assert not ResumeVersion.objects.exists()


def test_scanner_outage_fails_closed(client: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(data: bytes) -> ScanResult:
        raise ScanUnavailable("down")

    monkeypatch.setattr(resume_services, "scan_bytes", broken)
    assert upload(client).status_code == 503


def test_clamd_reply_parsing() -> None:
    assert parse_reply("stream: OK").status == "clean"
    infected = parse_reply("stream: Eicar-Signature FOUND")
    assert (infected.status, infected.signature) == ("infected", "Eicar-Signature")
    with pytest.raises(ScanUnavailable):
        parse_reply("INSTREAM size limit exceeded. ERROR")


def test_pdf_upload_extracts_text(client: APIClient) -> None:
    pdf = build_pdf(["Jane Example", "jane@example.com", "SKILLS", "Python, Django"])
    body = upload(client, pdf, "jane.pdf").json()
    assert body["extraction_status"] == "completed"
    assert body["page_count"] == 1


def test_unreadable_pdf_marks_extraction_failed(client: APIClient) -> None:
    body = upload(client, b"%PDF-1.4\nthis is not a real pdf", "broken.pdf").json()
    assert body["extraction_status"] == "failed"
    assert body["extraction_error_code"] in {"corrupt_file", "internal_error"}
    retry = client.post(f"/api/v1/resumes/versions/{body['id']}/extract/")
    assert retry.status_code == 202
    assert retry.json()["extraction_status"] == "failed"
    assert ResumeVersion.objects.get(pk=body["id"]).extraction_attempts == 1


def test_extraction_task_is_idempotent(client: APIClient) -> None:
    version_id = upload(client).json()["id"]
    before = VerifiedProfessionalFact.objects.count()
    resume_services.run_extraction(version_id)  # already completed: no-op
    assert VerifiedProfessionalFact.objects.count() == before
    assert ResumeVersion.objects.get(pk=version_id).extraction_attempts == 1


def test_download_returns_original_bytes_as_attachment(client: APIClient) -> None:
    version_id = upload(client).json()["id"]
    response = client.get(f"/api/v1/resumes/versions/{version_id}/file/")
    assert response.status_code == 200
    assert response["Content-Disposition"].startswith("attachment")
    assert response["Cache-Control"] == "private, no-store"
    assert b"".join(response.streaming_content) == fixture_bytes()


def test_new_version_of_existing_resume(client: APIClient) -> None:
    first = upload(client).json()
    second = upload(client, fixture_bytes("experienced_backend.txt"), "v2.txt", resume_id=first["resume"])
    assert second.status_code == 201
    assert second.json()["version_number"] == 2
    detail = client.get(f"/api/v1/resumes/{first['resume']}/").json()
    assert [v["version_number"] for v in detail["versions"]] == [2, 1]


def test_soft_delete_hides_resume_and_drops_unreviewed_facts_only(client: APIClient, user: User) -> None:
    body = upload(client).json()
    verified = VerifiedProfessionalFact.objects.filter(owner=user, fact_type="skill").first()
    assert verified is not None
    client.post("/api/v1/profile/facts/review/", {"verify": [str(verified.pk)]}, format="json")

    assert client.delete(f"/api/v1/resumes/{body['resume']}/").status_code == 204
    assert client.get("/api/v1/resumes/").json() == []
    alive = VerifiedProfessionalFact.objects.filter(owner=user, deleted_at__isnull=True)
    assert list(alive.values_list("pk", flat=True)) == [verified.pk]
    # The file stays until the retention window passes.
    key = ResumeVersion.objects.get(pk=body["id"]).storage_key
    assert default_storage.exists(key)

    assert resume_services.purge_deleted_resumes(now=timezone.now() + timedelta(days=31)) == 1
    assert not default_storage.exists(key)
    assert not ResumeVersion.objects.filter(pk=body["id"]).exists()


def test_permanent_delete_removes_file_immediately(client: APIClient) -> None:
    body = upload(client).json()
    key = ResumeVersion.objects.get(pk=body["id"]).storage_key
    assert client.delete(f"/api/v1/resumes/{body['resume']}/?permanent=true").status_code == 204
    assert not default_storage.exists(key)


def test_master_resume_can_be_changed(client: APIClient) -> None:
    first = upload(client).json()["resume"]
    second = upload(client, fixture_bytes("experienced_backend.txt"), "other.txt").json()["resume"]
    assert client.patch(f"/api/v1/resumes/{second}/", {"is_master": True}, format="json").status_code == 200
    masters = {r["id"]: r["is_master"] for r in client.get("/api/v1/resumes/").json()}
    assert masters == {first: False, second: True}


def test_stuck_extraction_is_recovered(client: APIClient) -> None:
    version_id = upload(client).json()["id"]
    ResumeVersion.objects.filter(pk=version_id).update(
        extraction_status=ExtractionStatus.PROCESSING, updated_at=timezone.now() - timedelta(minutes=30)
    )
    assert resume_services.recover_stuck_extractions() == 1
    assert ResumeVersion.objects.get(pk=version_id).extraction_status == ExtractionStatus.COMPLETED
