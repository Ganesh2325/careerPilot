"""Data-principal rights: export everything we hold about a user, and delete the account."""

from __future__ import annotations

import json
from typing import Any

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.forms.models import model_to_dict
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record

from .models import ConsentRecord, ExportStatus, User, UserDataExportRequest
from .services import check_password_or_fail, revoke_all_tokens
from .tasks import build_data_export, delete_stored_files

_USER_FIELDS = ["id", "email", "full_name", "date_joined", "email_verified_at", "last_login"]


def _rows(queryset: Any, exclude: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    rows = []
    for obj in queryset:
        row = model_to_dict(obj, exclude=list(exclude))
        row["id"] = str(obj.pk)
        for field in ("created_at", "updated_at"):
            if hasattr(obj, field):
                row[field] = getattr(obj, field)
        rows.append(row)
    return rows


def collect_user_data(user: User) -> dict[str, Any]:
    from apps.agents.models import (
        AgentConversation,
        AgentExecution,
        AgentMessage,
        AgentSettings,
        AgentTask,
        AgentWorkflow,
        AgentWorkflowEvent,
        LLMUsage,
    )
    from apps.applications.models import (
        ApplicationAnswer,
        ApplicationApproval,
        ApplicationDocument,
        ApplicationDuplicateDecision,
        ApplicationQuestion,
        ApplicationStatusHistory,
        ApplicationSubmissionAttempt,
        CoverLetter,
        JobApplication,
    )
    from apps.jobs.models import (
        JobBoardSubscription,
        JobDeduplicationRecord,
        JobListing,
        JobMatch,
        JobSearchRun,
        JobSourceReference,
    )
    from apps.preferences.models import CareerSearchProfile, CompanyPreference, UserAutomationPermission
    from apps.profiles.models import CandidateProfile, ProfileVersion, VerifiedProfessionalFact
    from apps.resumes.models import Resume, ResumeChange, ResumeGeneration, ResumeVersion

    return {
        "exported_at": timezone.now(),
        "account": {f: getattr(user, f) for f in _USER_FIELDS},
        "consents": _rows(ConsentRecord.objects.filter(user=user), exclude=("user",)),
        "candidate_profile": _rows(CandidateProfile.objects.filter(owner=user), exclude=("owner",)),
        "professional_facts": _rows(VerifiedProfessionalFact.objects.filter(owner=user), exclude=("owner",)),
        "profile_versions": _rows(ProfileVersion.objects.filter(owner=user), exclude=("owner",)),
        "resumes": _rows(Resume.objects.filter(owner=user), exclude=("owner",)),
        "resume_versions": _rows(ResumeVersion.objects.filter(owner=user), exclude=("owner",)),
        "resume_generations": _rows(ResumeGeneration.objects.filter(owner=user), exclude=("owner",)),
        "resume_changes": _rows(ResumeChange.objects.filter(owner=user), exclude=("owner",)),
        "search_profiles": _rows(CareerSearchProfile.objects.filter(owner=user), exclude=("owner",)),
        "company_preferences": _rows(CompanyPreference.objects.filter(owner=user), exclude=("owner",)),
        "automation_permissions": _rows(UserAutomationPermission.objects.filter(owner=user), exclude=("owner",)),
        "job_board_subscriptions": _rows(JobBoardSubscription.objects.filter(owner=user), exclude=("owner",)),
        "job_listings": _rows(JobListing.objects.filter(owner=user), exclude=("owner",)),
        "job_source_references": _rows(JobSourceReference.objects.filter(owner=user), exclude=("owner",)),
        "job_deduplication_records": _rows(JobDeduplicationRecord.objects.filter(owner=user), exclude=("owner",)),
        "job_search_runs": _rows(JobSearchRun.objects.filter(owner=user), exclude=("owner",)),
        "job_matches": _rows(JobMatch.objects.filter(owner=user), exclude=("owner",)),
        "agent_settings": _rows(AgentSettings.objects.filter(owner=user), exclude=("owner",)),
        "agent_conversations": _rows(AgentConversation.objects.filter(owner=user), exclude=("owner",)),
        "agent_messages": _rows(AgentMessage.objects.filter(owner=user), exclude=("owner",)),
        "agent_workflows": _rows(AgentWorkflow.objects.filter(owner=user), exclude=("owner",)),
        "agent_tasks": _rows(AgentTask.objects.filter(owner=user), exclude=("owner",)),
        "agent_executions": _rows(AgentExecution.objects.filter(owner=user), exclude=("owner",)),
        "agent_workflow_events": _rows(AgentWorkflowEvent.objects.filter(owner=user), exclude=("owner",)),
        "llm_usage": _rows(LLMUsage.objects.filter(owner=user), exclude=("owner",)),
        **{
            key: _rows(model.objects.filter(owner=user), exclude=("owner",))
            for key, model in (
                ("applications", JobApplication),
                ("application_documents", ApplicationDocument),
                ("application_questions", ApplicationQuestion),
                ("application_answers", ApplicationAnswer),
                ("application_approvals", ApplicationApproval),
                ("application_submission_attempts", ApplicationSubmissionAttempt),
                ("application_duplicate_decisions", ApplicationDuplicateDecision),
                ("application_status_history", ApplicationStatusHistory),
                ("cover_letters", CoverLetter),
            )
        },
        "audit_log": _rows(AuditLog.objects.filter(actor=user), exclude=("actor",)),
    }


def request_data_export(user: User) -> UserDataExportRequest:
    export = UserDataExportRequest.objects.create(owner=user)
    record("privacy.export_requested", actor=user, target=export)
    transaction.on_commit(lambda: build_data_export.delay(str(export.pk)))
    return export


def run_data_export(export_id: str) -> None:
    export = UserDataExportRequest.objects.select_related("owner").get(pk=export_id)
    if export.status == ExportStatus.COMPLETED:
        return
    try:
        payload = json.dumps(collect_user_data(export.owner), cls=DjangoJSONEncoder, indent=2, default=str)
        key = default_storage.save(f"users/{export.owner_id}/exports/{export.pk}.json", ContentFile(payload))
    except Exception:
        export.status, export.error_code = ExportStatus.FAILED, "export_failed"
        export.save(update_fields=["status", "error_code", "updated_at"])
        raise
    export.status, export.storage_key, export.completed_at = ExportStatus.COMPLETED, key, timezone.now()
    export.save(update_fields=["status", "storage_key", "completed_at", "updated_at"])


def delete_account(user: User, *, password: str) -> None:
    """Delete the account and everything it owns. Files are removed after the transaction commits."""
    from apps.resumes.models import ResumeVersion

    check_password_or_fail(user, password)
    keys = list(ResumeVersion.objects.filter(owner=user).values_list("storage_key", flat=True))
    keys += list(
        UserDataExportRequest.objects.filter(owner=user).exclude(storage_key="").values_list("storage_key", flat=True)
    )
    user_ref = str(user.pk)
    with transaction.atomic():
        revoke_all_tokens(user)
        record("privacy.account_deleted", actor=user, target=user)
        user.delete()
        transaction.on_commit(lambda: delete_stored_files.delay(keys))
    # The audit row survives with actor=NULL and actor_ref set; no other personal data remains.
    AuditLog.objects.create(action="privacy.account_deletion_completed", actor_ref=user_ref, metadata={})
