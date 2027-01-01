"""JSON shapes of the Applications API (docs/api-reference.md)."""

from __future__ import annotations

from typing import Any

from apps.agents.presenters import iso
from apps.jobs.services import latest_match
from apps.resumes import generation as resume_service
from apps.resumes.rendering import ResumeDocument

from . import checks, duplicates, listing, preparation, services, state
from .models import ApprovalStatus, JobApplication, Readiness


def _id(value: Any) -> str | None:
    return str(value) if value else None


def summary(a: JobApplication) -> dict[str, Any]:
    return {
        "id": str(a.pk),
        "reference": a.reference,
        "job_id": _id(a.job_id),
        "job_title": a.job_title,
        "company_name": a.company_name,
        "location_text": a.location_text,
        "status": a.status,
        "application_url": a.application_url,
        "source": a.source,
        "match_score": a.match_score,
        "readiness": a.readiness,
        "duplicate_warning": a.duplicate_warning or None,
        "next_followup_at": iso(a.next_followup_at),
        "created_at": iso(a.created_at),
        "updated_at": iso(a.updated_at),
        "submitted_at": iso(a.submitted_at),
    }


_MATCH_REASONS = {
    "same_job": "Same job listing",
    "same_url": "Same job link",
    "same_requisition": "Same employer requisition number",
    "same_company_title_location": "Same company, title and location",
    "same_company_title": "Same company and title",
}


def _duplicate(found: duplicates.Conflicts) -> dict[str, Any]:
    level = found.level
    message = ""
    if level == duplicates.STRONG:
        message = (
            "Already applied: this vacancy was submitted."
            if found.already_applied is not None
            else "Already applied or in progress: another application is for this same vacancy."
        )
    elif level == duplicates.POSSIBLE:
        message = "Possible duplicate: review whether this is the same vacancy."
    return {
        "level": level,
        "message": message,
        "matches": [
            {
                "application_id": str(m.application.pk),
                "job_title": m.application.job_title,
                "company_name": m.application.company_name,
                "location_text": m.application.location_text,
                "status": m.application.status,
                "reason": _MATCH_REASONS[m.reason],
            }
            for m in found.matches
        ],
    }


def allowed_actions(a: JobApplication, found: duplicates.Conflicts | None = None) -> list[str]:
    actions: list[str] = []
    if a.job_id and (a.status in state.PREPARABLE or preparation.is_stale(a)):  # a listing is needed
        actions.append("prepare")
    if a.status in state.EDITABLE:
        actions += ["edit_answers", "edit_cover_letter"]
    if a.status == state.AWAITING_APPROVAL and a.readiness == Readiness.READY:
        actions.append("approve")
    if a.status == state.APPROVED:
        actions += ["revoke_approval", "mark_submitted"]
    if a.status == state.PREPARING or a.status in state.PRE_SUBMISSION:
        actions.append("reject")
    elif a.status not in state.INACTIVE and a.status != state.SUBMISSION_IN_PROGRESS:
        actions += ["update_status", "withdraw"]
    if a.status != state.PREPARING and services.can_delete(a):
        actions.append("delete")
    if listing.can_relink(a):
        actions.append("relink")
    found = found or services.duplicate_conflicts(a)
    if any(m.level == duplicates.POSSIBLE for m in found.matches):
        actions.append("confirm_separate")
    if a.status != state.APPROVED and a.status in state.PRE_SUBMISSION and a.approvals.exists():
        actions.append("report_past_submission")
    return actions


def _resume(a: JobApplication) -> dict[str, Any] | None:
    if a.resume_generation_id is None and a.resume_version_id is None:
        return None
    filename = a.resume_version.original_filename if a.resume_version else None
    if filename is None and a.resume_generation and a.resume_generation.document:
        filename = resume_service.export_filename(ResumeDocument.from_dict(a.resume_generation.document), "pdf")
    return {
        "version_id": _id(a.resume_version_id),
        "generation_id": _id(a.resume_generation_id),
        "filename": filename,
    }


def _match(a: JobApplication) -> dict[str, Any] | None:
    match = latest_match(a.owner, a.job) if a.job else None
    if match is None:
        return None
    report = match.report or {}
    return {
        "score": match.score,
        "category": match.category,
        "reasons_for": list(report.get("reasons_for") or []),
        "reasons_against": list(report.get("reasons_against") or []),
        "missing_required_skills": list(report.get("missing_required_skills") or []),
    }


def _question(q: Any) -> dict[str, Any]:
    answer = getattr(q, "answer", None)
    return {
        "id": str(q.pk),
        "key": q.key,
        "label": q.label,
        "field_type": q.field_type,
        "required": q.required,
        "sensitive": q.sensitive,
        "options": list(q.options),
        "order": q.order,
        "answer": {
            "text": answer.text if answer else "",
            "source": answer.source if answer else "none",
            "classification": answer.classification if answer else "requires_user_input",
            "requires_confirmation": answer.requires_confirmation if answer else False,
            "confirmed_at": iso(answer.confirmed_at) if answer else None,
            "verified_fact_ids": list(answer.verified_fact_ids) if answer else [],
        },
    }


def _letter(letter: Any) -> dict[str, Any] | None:
    if letter is None:
        return None
    return {
        "id": str(letter.pk),
        "version": letter.version,
        "text": letter.text,
        "tone": letter.tone,
        "length": letter.length,
        "source": letter.source,
        "quality_passed": letter.quality_passed,
        "findings": list(letter.findings),
        "created_at": iso(letter.created_at),
    }


def _quality(quality: dict[str, Any] | None) -> dict[str, Any] | None:
    """Results stored before checks named their document get it filled in."""
    if quality is None:
        return None
    rows = [{**c, "document": checks.DOCUMENTS.get(c["key"], "application")} for c in quality.get("checks") or []]
    return {**quality, "checks": rows}


def _approval_state(a: JobApplication) -> dict[str, Any]:
    rows = list(a.approvals.all())  # newest first
    found = next((x for x in rows if x.status == ApprovalStatus.ACTIVE), rows[0] if rows else None)
    if found is None:
        return {"status": "none", "approved_at": None, "expires_at": None, "reason": ""}
    return {
        "status": found.status,
        "approved_at": iso(found.approved_at),
        "expires_at": iso(found.expires_at),
        "reason": found.reason,
    }


def detail(a: JobApplication) -> dict[str, Any]:
    required, unconfirmed = checks.missing_answers(a)
    quality = a.quality
    blockers = list((quality or {}).get("blocking_findings") or [])
    if a.preparation_error and a.preparation_error not in blockers:
        blockers.insert(0, a.preparation_error)
    warnings = list((quality or {}).get("warnings") or [])
    if a.duplicate_warning and a.duplicate_warning not in warnings:
        warnings.append(a.duplicate_warning)
    if any(s.retrospective for s in a.submission_attempts.all()):
        warnings.append("This submission was reported after the approval had ended. CareerPilot did not submit it.")
        warnings += [message for _, message in checks.job_blockers(a) if message not in warnings]
    found = services.duplicate_conflicts(a)
    approvals = [
        {
            "id": str(x.pk),
            "status": x.status,
            "approved_at": iso(x.approved_at),
            "expires_at": iso(x.expires_at),
            "revoked_at": iso(x.revoked_at),
            "document_versions": list(x.document_versions),
        }
        for x in a.approvals.all()
    ]
    return {
        **summary(a),
        "user_notes": a.user_notes,
        "review_checksum": services.review_checksum(a),
        "resume": _resume(a),
        "match": _match(a),
        "questions": [_question(q) for q in a.questions.select_related("answer")],
        "documents": [
            {
                "id": str(d.pk),
                "type": d.type,
                "version": d.version,
                "status": d.status,
                "checksum": d.checksum,
                "resume_version_id": _id(d.resume_version_id),
                "generation_id": _id(d.generation_id),
                "created_at": iso(d.created_at),
                "approved_at": iso(d.approved_at),
            }
            for d in a.documents.all()
        ],
        "cover_letter": _letter(services.latest_letter(a)),
        "quality": _quality(quality),
        "approvals": approvals,
        "approval_state": _approval_state(a),
        "listing": listing.view(a),
        "preparation": {
            "stale": preparation.is_stale(a),
            "attempts": a.preparation_attempts,
            "last_error": a.preparation_error,
        },
        "history": [
            {
                "previous_status": h.previous_status,
                "new_status": h.new_status,
                "change_source": h.change_source,
                "reason": h.reason,
                "created_at": iso(h.created_at),
            }
            for h in a.history.all()
        ],
        "submission_attempts": [
            {
                "id": str(s.pk),
                "attempt_number": s.attempt_number,
                "channel": s.channel,
                "status": s.status,
                "attempted_at": iso(s.attempted_at),
                "confirmation_reference": s.confirmation_reference,
                "failure_message": s.failure_message,
                "retrospective": s.retrospective,
            }
            for s in a.submission_attempts.all()
        ],
        "missing_fields": [*required, *unconfirmed],
        "blockers": blockers,
        "warnings": warnings,
        "duplicate": _duplicate(found),
        "allowed_actions": allowed_actions(a, found),
    }
