from __future__ import annotations

import logging
from typing import Any

from django.db import transaction

from apps.core.logging import redact, request_id_var

from .models import AuditLog

events = logging.getLogger("careerpilot.events")


def log_event(event: str, *, target: Any = None, **codes: Any) -> None:
    """One structured warning line, written only if the surrounding transaction commits.

    ``codes`` are identifiers and reason codes. Never pass text the user or a job posting wrote."""
    fields = {"event": event, "target_id": str(target.pk) if target is not None else "", **codes}
    transaction.on_commit(lambda: events.warning(event, extra=redact(fields)))


def observe(event: str, *, actor: Any = None, target: Any = None, **codes: Any) -> None:
    """``log_event`` plus the matching audit row. The request id is added to both."""
    record(event, actor=actor, target=target, **codes)
    log_event(event, target=target, **codes)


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
