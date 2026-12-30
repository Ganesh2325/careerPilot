"""Account lifecycle: registration, verification, password reset, sign-out, consent."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib.auth import password_validation
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.audit.services import record
from apps.core.exceptions import DomainError

from .models import CONSENT_NOTICE_VERSION, ConsentPurpose, ConsentRecord, User, normalize_email
from .tasks import send_email
from .tokens import decode_uid, email_verification_token, encode_uid, password_reset_token

REQUIRED_SIGNUP_CONSENTS = (ConsentPurpose.TERMS_AND_PRIVACY, ConsentPurpose.RESUME_PROCESSING)


def _queue_email(to: str, subject: str, body: str) -> None:
    transaction.on_commit(lambda: send_email.delay(to=to, subject=subject, body=body))


def register_user(*, email: str, password: str, full_name: str, consents: list[str]) -> User | None:
    """Create an account. Returns None when the email is already registered.

    The API responds identically in both cases so it cannot be used to discover accounts;
    the existing owner gets an email telling them someone tried to sign up.
    """
    missing = [p.value for p in REQUIRED_SIGNUP_CONSENTS if p.value not in consents]
    if missing:
        raise DomainError("consent_required", "Required consents were not given.", details={"missing": missing})
    email = normalize_email(email)
    password_validation.validate_password(password, user=User(email=email, full_name=full_name))

    with transaction.atomic():
        existing = User.objects.filter(email=email).first()
        if existing is not None:
            _queue_email(
                existing.email,
                "Sign-up attempt for your CareerPilot account",
                "Someone tried to create a CareerPilot account with this email address. If this was you, "
                f"sign in or reset your password at {settings.FRONTEND_URL}/forgot-password. "
                "Otherwise you can ignore this message.",
            )
            record("auth.register_existing_email", target=existing)
            return None
        user = User.objects.create_user(email=email, password=password, full_name=full_name.strip())
        for purpose in consents:
            if purpose in ConsentPurpose.values:
                ConsentRecord.objects.create(user=user, purpose=purpose, notice_version=CONSENT_NOTICE_VERSION)
        record("auth.registered", actor=user, target=user, consents=sorted(consents))
        send_verification_email(user)
    return user


def send_verification_email(user: User) -> None:
    if user.is_email_verified:
        return
    token = email_verification_token.make_token(user)
    link = f"{settings.FRONTEND_URL}/verify-email?uid={encode_uid(user)}&token={token}"
    _queue_email(
        user.email,
        "Verify your CareerPilot email address",
        f"Confirm your email address to finish setting up CareerPilot:\n\n{link}\n\nThe link expires in one hour.",
    )


def _user_from_uid(uid: str) -> User | None:
    pk = decode_uid(uid)
    if pk is None:
        return None
    try:
        return User.objects.filter(pk=pk, is_active=True).first()
    except (ValueError, TypeError):  # malformed UUID
        return None


def verify_email(*, uid: str, token: str) -> User:
    user = _user_from_uid(uid)
    if user is None or not email_verification_token.check_token(user, token):
        raise DomainError("invalid_token", "This verification link is invalid or has expired.")
    user.email_verified_at = timezone.now()
    user.save(update_fields=["email_verified_at"])
    record("auth.email_verified", actor=user, target=user)
    return user


def request_password_reset(*, email: str) -> None:
    user = User.objects.filter(email=normalize_email(email), is_active=True).first()
    if user is None:
        return
    token = password_reset_token.make_token(user)
    link = f"{settings.FRONTEND_URL}/reset-password?uid={encode_uid(user)}&token={token}"
    _queue_email(
        user.email,
        "Reset your CareerPilot password",
        f"Use this link to choose a new password:\n\n{link}\n\n"
        "The link expires in one hour. If you did not ask for this, ignore this email.",
    )
    record("auth.password_reset_requested", target=user)


def reset_password(*, uid: str, token: str, new_password: str) -> User:
    user = _user_from_uid(uid)
    if user is None or not password_reset_token.check_token(user, token):
        raise DomainError("invalid_token", "This reset link is invalid or has expired.")
    password_validation.validate_password(new_password, user=user)
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        revoke_all_tokens(user)
        record("auth.password_reset", actor=user, target=user)
    return user


def revoke_all_tokens(user: User) -> None:
    """Invalidate every access and refresh token the user holds."""
    User.objects.filter(pk=user.pk).update(token_version=user.token_version + 1)
    user.token_version += 1
    for outstanding in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=outstanding)


def check_password_or_fail(user: User, password: str) -> None:
    if not user.check_password(password):
        raise DomainError("invalid_password", "Password is incorrect.", status_code=status.HTTP_403_FORBIDDEN)


def set_consent(user: User, *, purpose: str, granted: bool) -> ConsentRecord | None:
    if purpose not in ConsentPurpose.values:
        raise DomainError("unknown_purpose", "Unknown consent purpose.")
    with transaction.atomic():
        active = ConsentRecord.objects.select_for_update().filter(user=user, purpose=purpose, withdrawn_at__isnull=True)
        if granted:
            current = active.first()
            if current is None:
                current = ConsentRecord.objects.create(
                    user=user, purpose=purpose, notice_version=CONSENT_NOTICE_VERSION
                )
            record("privacy.consent_granted", actor=user, target=current, purpose=purpose)
            return current
        if purpose == ConsentPurpose.TERMS_AND_PRIVACY:
            raise DomainError(
                "consent_required_for_account",
                "This consent is needed to keep an account. Delete the account instead.",
            )
        active.update(withdrawn_at=timezone.now())
        record("privacy.consent_withdrawn", actor=user, purpose=purpose)
        return None


def has_consent(user: Any, purpose: str) -> bool:
    return ConsentRecord.objects.filter(user=user, purpose=purpose, withdrawn_at__isnull=True).exists()
