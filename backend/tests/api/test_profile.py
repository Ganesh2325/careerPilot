from __future__ import annotations

from typing import Any

from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.profiles.models import FactStatus, ProfileVersion, VerifiedProfessionalFact
from tests.api.test_resumes import fixture_bytes


def upload(client: APIClient, name: str = "fresher_fullstack.txt") -> dict[str, Any]:
    file = SimpleUploadedFile(name, fixture_bytes(name))
    return client.post("/api/v1/resumes/upload/", {"file": file}, format="multipart").json()


def facts(client: APIClient, **params: str) -> list[dict[str, Any]]:
    return client.get("/api/v1/profile/facts/", {"page_size": 100, **params}).json()["results"]


def test_profile_is_created_on_first_read(client: APIClient) -> None:
    body = client.get("/api/v1/profile/").json()
    assert body["onboarding_step"] == 1
    assert body["onboarding_completed"] is False
    assert body["current_version"] == 0


def test_extracted_experience_level_is_derived_until_user_overrides(client: APIClient) -> None:
    upload(client)
    profile = client.get("/api/v1/profile/").json()
    assert (profile["experience_level"], profile["experience_level_source"]) == ("fresher", "derived")

    client.patch("/api/v1/profile/", {"experience_level": "early_career"}, format="json")
    upload(client, "experienced_backend.txt")
    profile = client.get("/api/v1/profile/").json()
    assert (profile["experience_level"], profile["experience_level_source"]) == ("early_career", "user")


def test_review_verifies_valid_facts_and_holds_back_invalid_ones(client: APIClient, user: User) -> None:
    upload(client)
    skills = facts(client, fact_type="skill")
    bad = VerifiedProfessionalFact.objects.filter(owner=user, fact_type="experience").first()
    assert bad is not None
    bad.payload = {**bad.payload, "start": "2024-08", "end": "2024-06"}
    bad.save()

    result = client.post(
        "/api/v1/profile/facts/review/",
        {"verify": [skills[0]["id"], str(bad.pk)], "reject": [skills[1]["id"]]},
        format="json",
    ).json()
    assert (result["verified"], result["rejected"]) == (1, 1)
    assert list(result["needs_edit"]) == [str(bad.pk)]
    bad.refresh_from_db()
    assert bad.status == FactStatus.UNVERIFIED


def test_review_rejects_conflicts_and_foreign_ids(client: APIClient, other_client: APIClient) -> None:
    upload(other_client)
    foreign = facts(other_client)[0]["id"]
    response = client.post("/api/v1/profile/facts/review/", {"verify": [foreign]}, format="json")
    assert response.status_code == 404
    upload(client)
    mine = facts(client)[0]["id"]
    conflict = client.post("/api/v1/profile/facts/review/", {"verify": [mine], "reject": [mine]}, format="json")
    assert conflict.status_code == 400


def test_editing_a_fact_verifies_it_and_validates_payload(client: APIClient) -> None:
    upload(client)
    experience = facts(client, fact_type="experience")[0]
    invalid = client.patch(
        f"/api/v1/profile/facts/{experience['id']}/",
        {"payload": {**experience["payload"], "start": "2024-08", "end": "2024-01"}},
        format="json",
    )
    assert invalid.status_code == 400
    assert invalid.json()["error"]["code"] == "invalid_payload"

    edited = client.patch(
        f"/api/v1/profile/facts/{experience['id']}/",
        {"payload": {**experience["payload"], "location": "Bengaluru, India"}},
        format="json",
    ).json()
    assert edited["status"] == "verified"
    assert edited["payload"]["location"] == "Bengaluru, India"


def test_user_entered_facts_are_verified_and_deduplicated(client: APIClient) -> None:
    payload = {"fact_type": "skill", "payload": {"name": "Terraform", "category": "cloud_devops"}}
    created = client.post("/api/v1/profile/facts/", payload, format="json")
    assert created.status_code == 201
    assert created.json()["status"] == "verified"
    assert created.json()["origin"] == "user_entry"
    duplicate = client.post(
        "/api/v1/profile/facts/", {"fact_type": "skill", "payload": {"name": " terraform "}}, format="json"
    )
    assert duplicate.status_code == 409


def test_invalid_fact_payloads(client: APIClient) -> None:
    cases = [
        {"fact_type": "contact_email", "payload": {"value": "not-an-email"}},
        {"fact_type": "link", "payload": {"kind": "github", "url": "javascript:alert(1)"}},
        {"fact_type": "experience", "payload": {"bullets": ["no title or org"]}},
        {"fact_type": "education", "payload": {"start": "2020-13"}},
    ]
    for case in cases:
        assert client.post("/api/v1/profile/facts/", case, format="json").status_code == 400, case


def test_versions_snapshot_only_verified_facts(client: APIClient, user: User) -> None:
    upload(client)
    skill = facts(client, fact_type="skill")[0]
    client.post("/api/v1/profile/facts/review/", {"verify": [skill["id"]]}, format="json")
    client.delete(f"/api/v1/profile/facts/{skill['id']}/")

    versions = client.get("/api/v1/profile/versions/").json()["results"]
    assert [(v["version"], v["reason"]) for v in versions] == [(2, "fact_deleted"), (1, "facts_reviewed")]
    assert [f["id"] for f in versions[1]["snapshot"]["facts"]] == [skill["id"]]
    assert versions[0]["snapshot"]["facts"] == []
    assert ProfileVersion.objects.filter(owner=user).count() == 2


def test_rejected_claims_do_not_return_on_reupload(client: APIClient, user: User) -> None:
    upload(client)
    unknown = next(f for f in facts(client, fact_type="skill") if f["payload"]["name"] == "Kubeflow Pipelines")
    client.post("/api/v1/profile/facts/review/", {"reject": [unknown["id"]]}, format="json")
    client.post(f"/api/v1/resumes/versions/{upload(client)['id']}/extract/")
    names = [f["payload"]["name"] for f in facts(client, fact_type="skill", status="unverified")]
    assert "Kubeflow Pipelines" not in names
    assert VerifiedProfessionalFact.objects.filter(owner=user, payload__name="Kubeflow Pipelines").count() == 1


def test_new_resume_replaces_unreviewed_facts_but_keeps_verified(client: APIClient, user: User) -> None:
    upload(client)
    keep = facts(client, fact_type="skill")[0]
    client.post("/api/v1/profile/facts/review/", {"verify": [keep["id"]]}, format="json")
    upload(client, "experienced_backend.txt")
    alive = VerifiedProfessionalFact.objects.filter(owner=user, deleted_at__isnull=True)
    emails = list(alive.filter(fact_type="contact_email").values_list("payload__value", flat=True))
    assert emails == ["priya.sharma@example.org"]
    assert alive.filter(pk=keep["id"], status=FactStatus.VERIFIED).exists()


def test_facts_filters_validate_values(client: APIClient) -> None:
    assert client.get("/api/v1/profile/facts/", {"status": "bogus"}).status_code == 400


def test_onboarding_completes_once_required_details_exist(client: APIClient) -> None:
    client.patch(
        "/api/v1/profile/",
        {"headline": "Backend developer", "location": "Pune", "phone": "+91 90000 00000"},
        format="json",
    )
    upload(client)
    ids = [f["id"] for f in facts(client, status="unverified")]
    client.post("/api/v1/profile/facts/review/", {"verify": ids}, format="json")
    client.post(
        "/api/v1/profile/search-profiles/",
        {
            "name": "Backend",
            "target_titles": ["Backend Developer"],
            "locations": ["India"],
            "work_modes": ["remote"],
            "employment_types": ["full_time"],
            "experience_levels": ["fresher"],
            "required_skills": ["Java"],
            "industries": ["Software"],
        },
        format="json",
    )
    missing = client.get("/api/v1/profile/onboarding/").json()["missing"]
    assert all(items == [] for items in missing.values()), missing
    done = client.patch("/api/v1/profile/onboarding/", {"completed": True}, format="json").json()
    assert (done["onboarding_step"], done["onboarding_completed"]) == (9, True)


def test_onboarding_progress(client: APIClient) -> None:
    assert client.patch("/api/v1/profile/onboarding/", {"step": 4}, format="json").json()["onboarding_step"] == 4
    refused = client.patch("/api/v1/profile/onboarding/", {"completed": True}, format="json")
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "onboarding_incomplete"
    assert {"basics", "resume", "review", "preferences", "companies"} <= set(refused.json()["error"]["details"])
    assert client.patch("/api/v1/profile/onboarding/", {"step": 12}, format="json").status_code == 400
