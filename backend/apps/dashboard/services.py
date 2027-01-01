"""Dashboard summary computed from stored records. Metrics without a data source yet are null."""

from __future__ import annotations

from typing import Any

from django.db.models import Count

from apps.accounts.models import ConsentPurpose
from apps.accounts.services import has_consent
from apps.agents.models import AgentWorkflow, AgentWorkflowEvent
from apps.agents.services import get_settings as get_agent_settings
from apps.applications import state as application_state
from apps.applications.models import JobApplication
from apps.applications.services import sync_approvals
from apps.audit.models import AuditLog
from apps.jobs.models import JobListing, UserState
from apps.jobs.services import listings_for
from apps.preferences.models import CareerSearchProfile
from apps.profiles.models import FactStatus, VerifiedProfessionalFact
from apps.profiles.services import get_profile
from apps.resumes.models import ExtractionStatus, Resume, ResumeKind, ResumeVersion, VersionKind

# Pipeline metrics shown on the dashboard. Ones without recorded data are reported as not tracked.
PIPELINE_METRICS = (
    "jobs_discovered",
    "relevant_opportunities",
    "shortlisted",
    "applications_prepared",
    "awaiting_approval",
    "submitted",
    "interviews",
    "upcoming_follow_ups",
)

ACTIVITY_LABELS = {
    "auth.registered": "Account created",
    "auth.email_verified": "Email verified",
    "auth.login": "Signed in",
    "auth.password_reset": "Password changed",
    "resume.uploaded": "Resume uploaded",
    "resume.extracted": "Resume analyzed",
    "resume.extraction_failed": "Resume analysis failed",
    "resume.deleted": "Resume deleted",
    "profile.facts_reviewed": "Profile items reviewed",
    "profile.fact_created": "Profile item added",
    "profile.fact_updated": "Profile item edited",
    "profile.updated": "Profile details updated",
    "preferences.search_profile_saved": "Search profile saved",
    "preferences.automation_permission_changed": "Automation permission changed",
    "privacy.consent_granted": "Consent given",
    "privacy.consent_withdrawn": "Consent withdrawn",
    "privacy.export_requested": "Data export requested",
    "jobs.search_started": "Job search started",
    "jobs.manual_created": "Job added manually",
    "jobs.imported_from_url": "Job imported from a link",
    "jobs.saved": "Job saved",
    "jobs.rejected": "Job rejected",
    "agents.workflow_started": "Job search workflow started",
    "agents.workflow_completed": "Job search workflow completed",
    "agents.workflow_completed_with_errors": "Job search workflow finished with errors",
    "agents.workflow_failed": "Job search workflow failed",
    "agents.workflow_cancelled": "Job search workflow cancelled",
    "resume.tailored_accepted": "Tailored resume saved",
    "applications.created": "Application draft created",
    "applications.approved": "Application approved",
    "applications.submission_reported": "Application marked as submitted",
}
WORKFLOW_EVENT_LABELS = {"workflow.report": "Search report ready"}
WORKFLOW_METRICS = ("relevant_opportunities", "shortlisted")


def _shortlisted(user: Any) -> int:
    """Distinct jobs that appear in any workflow report's shortlist and still exist, not rejected."""
    ids: set[str] = set()
    for report in AgentWorkflow.objects.for_user(user).exclude(report__isnull=True).values_list("report", flat=True):
        ids |= {str(m.get("job_id")) for m in (report or {}).get("top_matches") or []}
    if not ids:
        return 0
    return JobListing.objects.for_user(user).filter(pk__in=ids).exclude(user_state=UserState.REJECTED).count()


def build_summary(user: Any) -> dict[str, Any]:
    profile = get_profile(user)
    fact_counts = dict(
        VerifiedProfessionalFact.objects.for_user(user).alive().values_list("status").annotate(n=Count("id"))
    )
    resumes = Resume.objects.for_user(user).alive().exclude(kind=ResumeKind.TAILORED)  # uploaded resumes
    latest = (
        ResumeVersion.objects.for_user(user)
        .filter(resume__deleted_at__isnull=True, kind=VersionKind.ORIGINAL_UPLOAD)
        .order_by("-created_at")
        .first()
    )
    tailored = (
        ResumeVersion.objects.for_user(user).filter(resume__deleted_at__isnull=True, kind=VersionKind.TAILORED).count()
    )
    search_profiles = CareerSearchProfile.objects.for_user(user).filter(is_active=True).count()
    jobs_discovered = JobListing.objects.for_user(user).exclude(user_state=UserState.REJECTED).count()

    actions: list[dict[str, str]] = []
    if not user.is_email_verified:
        actions.append({"code": "verify_email", "title": "Verify your email address", "href": "/settings/account"})
    if not has_consent(user, ConsentPurpose.RESUME_PROCESSING):
        actions.append(
            {"code": "allow_resume_processing", "title": "Allow resume processing", "href": "/settings/privacy"}
        )
    if latest is None:
        actions.append({"code": "upload_resume", "title": "Upload your latest resume", "href": "/resumes"})
    elif latest.extraction_status == ExtractionStatus.FAILED:
        actions.append(
            {"code": "fix_resume", "title": "Resume analysis failed; upload another file", "href": "/resumes"}
        )
    if fact_counts.get(FactStatus.UNVERIFIED, 0):
        actions.append(
            {
                "code": "review_profile",
                "title": f"Review {fact_counts[FactStatus.UNVERIFIED]} extracted profile items",
                "href": "/profile/review",
            }
        )
    if search_profiles == 0:
        actions.append(
            {"code": "set_preferences", "title": "Set your target roles and locations", "href": "/profile/preferences"}
        )
    elif not JobListing.objects.for_user(user).exists():
        actions.append({"code": "run_job_search", "title": "Run your first job search", "href": "/jobs"})
    if profile.onboarding_completed_at is None:
        actions.append({"code": "finish_onboarding", "title": "Finish onboarding", "href": "/onboarding"})

    min_score = get_agent_settings(user).min_match_score
    sync_approvals(user)  # expired approvals go back to the queue
    applications = JobApplication.objects.for_user(user)
    interview_statuses = (application_state.INTERVIEW_SCHEDULED, application_state.INTERVIEW_COMPLETED)
    tracked = {
        "applications_prepared": applications.filter(prepared_at__isnull=False)
        .exclude(status=application_state.WITHDRAWN)
        .count(),
        "awaiting_approval": applications.filter(status=application_state.AWAITING_APPROVAL).count(),
        "submitted": applications.filter(submitted_at__isnull=False).count(),
        "interviews": applications.filter(status__in=interview_statuses).count(),
        "jobs_discovered": jobs_discovered,
        "relevant_opportunities": listings_for(user)
        .exclude(user_state=UserState.REJECTED)
        .filter(match_score__gte=min_score)
        .count(),
        "shortlisted": _shortlisted(user),
    }

    audit = AuditLog.objects.filter(actor=user, action__in=ACTIVITY_LABELS).order_by("-created_at")[:10]
    items = [{"action": a.action, "label": ACTIVITY_LABELS[a.action], "created_at": a.created_at} for a in audit]
    events = AgentWorkflowEvent.objects.for_user(user).filter(type__in=WORKFLOW_EVENT_LABELS).order_by("-created_at")
    for e in events[:10]:
        headline = (e.payload or {}).get("headline")
        label = WORKFLOW_EVENT_LABELS[e.type] + (f": {headline}" if headline else "")
        items.append({"action": "agents.report_ready", "label": label[:200], "created_at": e.created_at})
    items.sort(key=lambda i: i["created_at"], reverse=True)
    return {
        "profile": {
            "email_verified": user.is_email_verified,
            "onboarding_step": profile.onboarding_step,
            "onboarding_completed": profile.onboarding_completed_at is not None,
            "experience_level": profile.experience_level or None,
            "profile_version": profile.current_version,
        },
        "resumes": {
            "count": resumes.count(),
            "latest_extraction_status": latest.extraction_status if latest else None,
            "tailored": tailored,  # accepted tailored versions
        },
        "facts": {status: fact_counts.get(status, 0) for status in FactStatus.values},
        "search_profiles": search_profiles,
        "pipeline": {name: {"value": tracked.get(name), "tracked": name in tracked} for name in PIPELINE_METRICS},
        "next_actions": actions,
        "recent_activity": items[:10],
    }
