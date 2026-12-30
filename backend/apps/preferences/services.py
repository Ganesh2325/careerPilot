from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.audit.services import record
from apps.core.exceptions import DomainError

from .models import UNAVAILABLE_SCOPES, AutomationScope, CareerSearchProfile, UserAutomationPermission


def normalize_company(name: str) -> str:
    return " ".join(name.lower().split())


@transaction.atomic
def save_search_profile(user: Any, instance: CareerSearchProfile | None, data: dict[str, Any]) -> CareerSearchProfile:
    profiles = CareerSearchProfile.objects.for_user(user)
    make_default = data.get("is_default") or (instance is None and not profiles.exists())
    if make_default:
        profiles.exclude(pk=getattr(instance, "pk", None)).filter(is_default=True).update(is_default=False)
        data["is_default"] = True
    if instance is None:
        instance = CareerSearchProfile(owner=user)
    for field, value in data.items():
        setattr(instance, field, value)
    instance.save()
    record("preferences.search_profile_saved", actor=user, target=instance)
    return instance


def automation_permissions(user: Any) -> list[dict[str, Any]]:
    stored = {p.scope: p for p in UserAutomationPermission.objects.for_user(user)}
    result = []
    for scope in AutomationScope:
        perm = stored.get(scope.value)
        result.append(
            {
                "scope": scope.value,
                "description": scope.label,
                "granted": bool(perm and perm.granted),
                "available": scope not in UNAVAILABLE_SCOPES,
                "granted_at": perm.granted_at if perm else None,
                "revoked_at": perm.revoked_at if perm else None,
            }
        )
    return result


@transaction.atomic
def set_automation_permission(user: Any, *, scope: str, granted: bool) -> None:
    if granted and scope in UNAVAILABLE_SCOPES:
        raise DomainError(
            "scope_unavailable",
            "Automatic submission is not available. Every application needs your approval before it is sent.",
        )
    perm, _ = UserAutomationPermission.objects.select_for_update().get_or_create(owner=user, scope=scope)
    now = timezone.now()
    if granted and not perm.granted:
        perm.granted, perm.granted_at, perm.revoked_at = True, now, None
    elif not granted and perm.granted:
        perm.granted, perm.revoked_at = False, now
    perm.save()
    record("preferences.automation_permission_changed", actor=user, scope=scope, granted=granted)


def revoke_all_automation(user: Any) -> int:
    now = timezone.now()
    count = UserAutomationPermission.objects.for_user(user).filter(granted=True).update(granted=False, revoked_at=now)
    record("preferences.automation_disabled", actor=user, revoked=count)
    return count
