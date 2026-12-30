from __future__ import annotations

from typing import Any

from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.tokens import RefreshToken

TOKEN_VERSION_CLAIM = "tv"  # noqa: S105 - claim name, not a secret


def issue_tokens(user: Any) -> RefreshToken:
    refresh = RefreshToken.for_user(user)
    refresh[TOKEN_VERSION_CLAIM] = user.token_version
    return refresh


def token_version_matches(user: Any, token: Any) -> bool:
    return token.get(TOKEN_VERSION_CLAIM) == getattr(user, "token_version", None)


class CareerPilotJWTAuthentication(JWTAuthentication):
    """Rejects access tokens whose token version no longer matches the user's."""

    def get_user(self, validated_token: Any) -> Any:
        user = super().get_user(validated_token)
        if not token_version_matches(user, validated_token):
            raise AuthenticationFailed("Token has been revoked.", code="token_revoked")
        return user
