"""Dashboard summary computed from stored records. Metrics without a data source yet are null."""

from __future__ import annotations

from typing import Any

from django.db.models import Count

from apps.accounts.models import ConsentPurpose
from apps.accounts.services import has_consent
from apps.audit.models import AuditLog
from apps.jobs.models import JobListing, UserState
from apps.preferences.models import CareerSearchProfile
from apps.profiles.models import FactStatus, VerifiedProfessionalFact
from apps.profiles.services import get_profile
from apps.resumes.models import ExtractionStatus, Resume, ResumeVersion

# Pipeline metrics and the phase that starts recording them.
PIPELINE_METRICS = {
    "jobs_discovered": 2,
    "relevant_opportunities": 3,
    "shortlisted": 3,
    "applications_prepared": 5,
    "awaiting_approval": 5,
    "submitted": 5,
    "interviews": 5,
    "upcoming_follow_ups": 7,
}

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
}


def build_summary(user: Any) -> dict[str, Any]:
    profile = get_profile(user)
    fact_counts = dict(
        VerifiedProfessionalFact.objects.for_user(user).alive().values_list("status").annotate(n=Count("id"))
    )
    resumes = Resume.objects.for_user(user).alive()
    latest = (
        ResumeVersion.objects.for_user(user).filter(resume__deleted_at__isnull=True).order_by("-created_at").first()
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

    activity = AuditLog.objects.filter(actor=user, action__in=ACTIVITY_LABELS).order_by("-created_at")[:10]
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
        },
        "facts": {status: fact_counts.get(status, 0) for status in FactStatus.values},
        "search_profiles": search_profiles,
        "pipeline": {
            name: (
                {"value": jobs_discovered, "tracked": True, "available_in_phase": phase}
                if name == "jobs_discovered"
                else {"value": None, "tracked": False, "available_in_phase": phase}
            )
            for name, phase in PIPELINE_METRICS.items()
        },
        "next_actions": actions,
        "recent_activity": [
            {"action": a.action, "label": ACTIVITY_LABELS[a.action], "created_at": a.created_at} for a in activity
        ],
    }
