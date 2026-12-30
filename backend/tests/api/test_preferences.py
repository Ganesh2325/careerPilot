from __future__ import annotations

from rest_framework.test import APIClient

BASE = "/api/v1/profile/search-profiles/"


def create(client: APIClient, **fields):  # type: ignore[no-untyped-def]
    body = {"name": "Java Backend", "target_titles": ["Backend Developer"], **fields}
    return client.post(BASE, body, format="json")


def test_first_search_profile_becomes_default(client: APIClient) -> None:
    response = create(
        client,
        locations=["Bengaluru", "Remote India"],
        work_modes=["remote", "hybrid"],
        experience_levels=["fresher", "early_career"],
        required_skills=["Java", "Spring Boot", "Java"],
        salary_currency="INR",
        min_salary=600000,
        preferred_salary=900000,
        posting_freshness_days=7,
    )
    assert response.status_code == 201, response.json()
    body = response.json()
    assert body["is_default"] is True
    assert body["required_skills"] == ["Java", "Spring Boot"]
    assert body["requires_sponsorship"] is None  # never inferred


def test_default_moves_to_new_profile(client: APIClient) -> None:
    first = create(client).json()
    second = create(client, name="AI Engineer", is_default=True).json()
    listing = {p["id"]: p["is_default"] for p in client.get(BASE).json()["results"]}
    assert listing == {first["id"]: False, second["id"]: True}


def test_search_profile_validation(client: APIClient) -> None:
    assert create(client, target_titles=[]).status_code == 400
    assert create(client, work_modes=["moon"]).status_code == 400
    assert create(client, min_salary=500000).json()["error"]["details"]["salary_currency"]
    bad_range = create(client, salary_currency="INR", min_salary=900000, preferred_salary=100)
    assert "preferred_salary" in bad_range.json()["error"]["details"]
    create(client)
    assert create(client).status_code == 409


def test_update_and_delete(client: APIClient) -> None:
    profile = create(client).json()
    updated = client.patch(f"{BASE}{profile['id']}/", {"locations": ["Pune"]}, format="json")
    assert updated.json()["locations"] == ["Pune"]
    assert client.delete(f"{BASE}{profile['id']}/").status_code == 204
    assert client.get(BASE).json()["count"] == 0


def test_company_preferences(client: APIClient, other_client: APIClient) -> None:
    url = "/api/v1/profile/companies/"
    assert client.post(url, {"kind": "excluded", "name": "Example Corp"}, format="json").status_code == 201
    duplicate = client.post(url, {"kind": "excluded", "name": "  example   corp "}, format="json")
    assert duplicate.status_code == 409
    assert client.post(url, {"kind": "target", "name": "Example Corp"}, format="json").status_code == 201
    assert client.get(url, {"kind": "excluded"}).json()["count"] == 1

    foreign = create(other_client).json()["id"]
    response = client.post(url, {"kind": "target", "name": "Acme", "search_profile": foreign}, format="json")
    assert response.status_code == 400


def test_automation_permissions_default_off_and_auto_submit_unavailable(client: APIClient) -> None:
    url = "/api/v1/profile/automation-permissions/"
    perms = client.get(url).json()
    assert all(p["granted"] is False for p in perms)
    assert next(p for p in perms if p["scope"] == "auto_submit")["available"] is False

    refused = client.put(url, {"scope": "auto_submit", "granted": True}, format="json")
    assert refused.status_code == 400
    assert refused.json()["error"]["code"] == "scope_unavailable"

    granted = client.put(url, {"scope": "outreach_drafts", "granted": True}, format="json").json()
    assert next(p for p in granted if p["scope"] == "outreach_drafts")["granted"] is True

    disabled = client.post(f"{url}disable-all/").json()
    entry = next(p for p in disabled if p["scope"] == "outreach_drafts")
    assert entry["granted"] is False
    assert entry["revoked_at"] is not None
