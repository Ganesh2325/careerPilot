from __future__ import annotations

import re
from typing import Any

from django.conf import settings
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts.models import ConsentRecord, User
from apps.audit.models import AuditLog
from tests.api.conftest import PASSWORD

REQUIRED_CONSENTS = ["terms_and_privacy", "resume_processing"]
CSRF = {"HTTP_X_CSRF_PROTECTION": "1"}


def register(anon: APIClient, email: str = "Asha@Example.com", **overrides: Any):  # type: ignore[no-untyped-def]
    body = {"email": email, "password": PASSWORD, "full_name": "Asha Rao", "consents": REQUIRED_CONSENTS, **overrides}
    return anon.post("/api/v1/auth/register/", body, format="json")


def link_params(body: str) -> dict[str, str]:
    match = re.search(r"uid=([^&\s]+)&token=([^\s]+)", body)
    assert match, body
    return {"uid": match.group(1), "token": match.group(2)}


def login(anon: APIClient, email: str, password: str = PASSWORD):  # type: ignore[no-untyped-def]
    return anon.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")


# --------------------------------------------------------------------------- registration and verification


def test_register_creates_unverified_user_with_consents_and_sends_link(anon: APIClient) -> None:
    response = register(anon)
    assert response.status_code == 202
    user = User.objects.get(email="asha@example.com")
    assert not user.is_email_verified
    assert sorted(ConsentRecord.objects.filter(user=user).values_list("purpose", flat=True)) == sorted(
        REQUIRED_CONSENTS
    )
    assert len(mail.outbox) == 1
    assert "/verify-email?uid=" in mail.outbox[0].body
    assert PASSWORD not in str(AuditLog.objects.values_list("metadata", flat=True))


def test_register_requires_consents(anon: APIClient) -> None:
    response = register(anon, consents=["terms_and_privacy"])
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "consent_required"
    assert not User.objects.exists()


def test_register_rejects_weak_password(anon: APIClient) -> None:
    response = register(anon, password="password123")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "weak_password"


def test_register_existing_email_looks_identical_and_notifies_owner(anon: APIClient, user: User) -> None:
    response = register(anon, email=user.email.upper())
    assert response.status_code == 202
    assert User.objects.filter(email=user.email).count() == 1
    assert len(mail.outbox) == 1
    assert "tried to create" in mail.outbox[0].body


def test_verify_email_is_single_use(anon: APIClient) -> None:
    register(anon)
    params = link_params(mail.outbox[0].body)
    first = anon.post("/api/v1/auth/verify-email/", params, format="json")
    assert first.status_code == 200
    assert first.json()["email_verified"] is True
    second = anon.post("/api/v1/auth/verify-email/", params, format="json")
    assert second.status_code == 400
    assert second.json()["error"]["code"] == "invalid_token"


def test_verify_email_rejects_garbage(anon: APIClient) -> None:
    response = anon.post("/api/v1/auth/verify-email/", {"uid": "not-base64!", "token": "x"}, format="json")
    assert response.status_code == 400


# --------------------------------------------------------------------------- login, refresh, logout


def test_login_wrong_password_is_generic_401(anon: APIClient, user: User) -> None:
    for email in (user.email, "nobody@example.com"):
        response = anon.post("/api/v1/auth/login/", {"email": email, "password": "wrong-password-1"}, format="json")
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Email or password is incorrect."


def test_login_sets_secure_refresh_cookie_and_returns_access(anon: APIClient, user: User) -> None:
    response = login(anon, user.email.upper())
    assert response.status_code == 200
    cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
    assert cookie["httponly"]
    assert cookie["secure"]
    assert cookie["samesite"] == "Lax"
    assert cookie["path"] == "/api/v1/auth/"
    assert "refresh" not in response.json()
    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {response.json()['access']}")
    assert me.get("/api/v1/auth/me/").json()["email"] == user.email


def test_inactive_user_cannot_login(anon: APIClient, make_user) -> None:  # type: ignore[no-untyped-def]
    inactive = make_user(is_active=False)
    assert login(anon, inactive.email).status_code == 401


def test_private_endpoints_require_authentication(anon: APIClient) -> None:
    for path in ("/api/v1/auth/me/", "/api/v1/profile/", "/api/v1/resumes/", "/api/v1/dashboard/summary/"):
        assert anon.get(path).status_code == 401, path


def test_refresh_requires_csrf_header(anon: APIClient, user: User) -> None:
    login(anon, user.email)
    response = anon.post("/api/v1/auth/refresh/")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_header_missing"


def test_refresh_rotates_and_detects_reuse(anon: APIClient, user: User) -> None:
    login(anon, user.email)
    stolen = anon.cookies[settings.REFRESH_COOKIE_NAME].value

    rotated = anon.post("/api/v1/auth/refresh/", **CSRF)
    assert rotated.status_code == 200
    new_cookie = anon.cookies[settings.REFRESH_COOKIE_NAME].value
    assert new_cookie != stolen

    attacker = APIClient()
    attacker.cookies[settings.REFRESH_COOKIE_NAME] = stolen
    assert attacker.post("/api/v1/auth/refresh/", **CSRF).status_code == 401

    # Reuse of a rotated token revokes the whole session family, including the legitimate one.
    assert anon.post("/api/v1/auth/refresh/", **CSRF).status_code == 401
    me = APIClient()
    me.credentials(HTTP_AUTHORIZATION=f"Bearer {rotated.json()['access']}")
    assert me.get("/api/v1/auth/me/").status_code == 401
    assert AuditLog.objects.filter(action="auth.refresh_token_reuse_detected").exists()


def test_logout_blacklists_refresh_token(anon: APIClient, user: User) -> None:
    login(anon, user.email)
    token = anon.cookies[settings.REFRESH_COOKIE_NAME].value
    response = anon.post("/api/v1/auth/logout/", **CSRF)
    assert response.status_code == 204
    replay = APIClient()
    replay.cookies[settings.REFRESH_COOKIE_NAME] = token
    assert replay.post("/api/v1/auth/refresh/", **CSRF).status_code == 401


def test_logout_all_revokes_access_tokens(client: APIClient) -> None:
    assert client.post("/api/v1/auth/logout-all/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 401


# --------------------------------------------------------------------------- password reset


def test_password_reset_unknown_email_sends_nothing(anon: APIClient) -> None:
    response = anon.post("/api/v1/auth/password-reset/", {"email": "ghost@example.com"}, format="json")
    assert response.status_code == 202
    assert mail.outbox == []


def test_password_reset_flow_revokes_existing_tokens(anon: APIClient, user: User) -> None:
    old = login(anon, user.email).json()["access"]
    anon.post("/api/v1/auth/password-reset/", {"email": user.email}, format="json")
    params = link_params(mail.outbox[0].body)

    weak = anon.post("/api/v1/auth/password-reset/confirm/", {**params, "new_password": "short"}, format="json")
    assert weak.status_code == 400

    response = anon.post(
        "/api/v1/auth/password-reset/confirm/", {**params, "new_password": "A-brand-new-pass-77"}, format="json"
    )
    assert response.status_code == 200

    stale = APIClient()
    stale.credentials(HTTP_AUTHORIZATION=f"Bearer {old}")
    assert stale.get("/api/v1/auth/me/").status_code == 401
    assert login(APIClient(), user.email).status_code == 401
    assert login(APIClient(), user.email, "A-brand-new-pass-77").status_code == 200
    reuse = anon.post(
        "/api/v1/auth/password-reset/confirm/", {**params, "new_password": "Another-pass-88-x"}, format="json"
    )
    assert reuse.status_code == 400


def test_me_patch_cannot_change_email(client: APIClient, user: User) -> None:
    response = client.patch("/api/v1/auth/me/", {"full_name": "New Name", "email": "x@evil.test"}, format="json")
    assert response.status_code == 200
    user.refresh_from_db()
    assert (user.full_name, user.email) == ("New Name", user.email)
    assert user.email != "x@evil.test"
