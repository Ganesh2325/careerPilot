from __future__ import annotations

from typing import Any

from rest_framework.permissions import BasePermission


class IsEmailVerified(BasePermission):
    message = "Verify your email address to use this feature."
    code = "email_not_verified"

    def has_permission(self, request: Any, view: Any) -> bool:
        return bool(getattr(request.user, "is_email_verified", False))
