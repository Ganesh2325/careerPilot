"""JSON shapes for resume tailoring (docs/api-reference.md, Resumes: tailoring)."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers

from .models import ResumeChange, ResumeGeneration

_dt = serializers.DateTimeField()


def iso(value: Any) -> str | None:
    return _dt.to_representation(value) if value else None


def job_ref(generation: ResumeGeneration) -> dict[str, Any] | None:
    job = generation.job
    if job is None:
        return None
    return {"id": str(job.pk), "title": job.title, "company_name": job.company_name}


def change_dict(change: ResumeChange) -> dict[str, Any]:
    return {
        "id": str(change.pk),
        "order": change.order,
        "type": change.type,
        "section": change.section,
        "target_id": change.target_id,
        "before": change.before,
        "after": change.after,
        "reason": change.reason,
        "fact_ids": [str(x) for x in change.fact_ids or []],
        "source": change.source,
        "reverted": change.reverted,
        "revertible": change.revertible,
    }


def generation_detail(generation: ResumeGeneration) -> dict[str, Any]:
    error = generation.error
    return {
        "id": str(generation.pk),
        "status": generation.status,
        "job": job_ref(generation),
        "profile_version": generation.profile_version,
        "options": {
            "page_limit": int(generation.options.get("page_limit") or 1),
            "page_size": generation.options.get("page_size") or "A4",
        },
        "decision": generation.decision or None,
        "decision_reason": generation.decision_reason,
        "document": generation.document,
        "original_document": generation.original_document,
        "changes": [change_dict(c) for c in generation.changes.order_by("order")],
        "keyword_coverage": generation.keyword_coverage,
        "quality": generation.quality,
        "layout": generation.layout,
        "original_layout": generation.original_layout,
        "provider": {"name": generation.provider, "model": generation.model, "is_mock": generation.is_mock},
        "rephrasing_source": generation.rephrasing_source if generation.rephrasing_source == "llm" else "none",
        "accepted_at": iso(generation.accepted_at),
        "saved_version_id": str(generation.saved_version_id) if generation.saved_version_id else None,
        "workflow_id": str(generation.workflow_id) if generation.workflow_id else None,
        "error": {"code": error.get("code"), "message": error.get("message")} if error else None,
        "created_at": iso(generation.created_at),
        "completed_at": iso(generation.completed_at),
    }


def generation_summary(generation: ResumeGeneration) -> dict[str, Any]:
    quality = generation.quality
    layout = generation.layout
    return {
        "id": str(generation.pk),
        "status": generation.status,
        "job": job_ref(generation),
        "decision": generation.decision or None,
        "quality_passed": bool(quality.get("passed")) if quality else None,
        "page_count": int(layout["page_count"]) if layout else None,
        "changes_count": getattr(generation, "active_changes", None)
        if getattr(generation, "active_changes", None) is not None
        else generation.changes.filter(reverted=False).count(),
        "accepted_at": iso(generation.accepted_at),
        "created_at": iso(generation.created_at),
    }
