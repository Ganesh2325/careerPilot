from __future__ import annotations

from typing import Any

from apps.core.logging import redact, request_id_var

from .models import AuditLog


def record(action: str, *, actor: Any = None, target: Any = None, **metadata: Any) -> AuditLog:
    actor_obj = actor if getattr(actor, "is_authenticated", False) else None
    return AuditLog.objects.create(
        actor=actor_obj,
        actor_ref=getattr(actor_obj, "pk", None),
        action=action,
        target_type=target.__class__.__name__ if target is not None else "",
        target_id=str(getattr(target, "pk", "")) if target is not None else "",
        request_id=request_id_var.get() or "",
        metadata=redact(metadata),
    )
