"""Career-search profiles, company targeting, and automation permissions (all off by default)."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from apps.core.models import OwnedModel


class WorkMode(models.TextChoices):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"


class EmploymentType(models.TextChoices):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    INTERNSHIP = "internship"
    CONTRACT = "contract"
    APPRENTICESHIP = "apprenticeship"


class CareerSearchProfile(OwnedModel):
    """One job-search target, e.g. "Java Backend" or "AI Engineer", with its own preferences."""

    name = models.CharField(max_length=80)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    target_titles = models.JSONField(default=list)
    alternative_titles = models.JSONField(default=list, blank=True)
    locations = models.JSONField(default=list, blank=True)
    countries = models.JSONField(default=list, blank=True)
    work_modes = models.JSONField(default=list, blank=True)
    employment_types = models.JSONField(default=list, blank=True)
    experience_levels = models.JSONField(default=list, blank=True)
    industries = models.JSONField(default=list, blank=True)
    company_categories = models.JSONField(default=list, blank=True)
    required_skills = models.JSONField(default=list, blank=True)
    optional_skills = models.JSONField(default=list, blank=True)
    excluded_technologies = models.JSONField(default=list, blank=True)
    salary_currency = models.CharField(max_length=3, blank=True)
    # Both salary preferences are annual amounts.
    min_salary = models.PositiveIntegerField(null=True, blank=True)
    preferred_salary = models.PositiveIntegerField(null=True, blank=True)
    posting_freshness_days = models.PositiveSmallIntegerField(null=True, blank=True)
    max_applications_per_run = models.PositiveSmallIntegerField(default=10)
    notice_period_days = models.PositiveSmallIntegerField(null=True, blank=True)
    # Eligibility answers are only ever what the user typed; never inferred.
    work_authorization = models.CharField(max_length=200, blank=True)
    requires_sponsorship = models.BooleanField(null=True, blank=True)
    schedule_preference = models.CharField(max_length=120, blank=True)

    class Meta:
        ordering = ["-is_default", "name"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "name"], name="unique_search_profile_name"),
            models.UniqueConstraint(fields=["owner"], condition=Q(is_default=True), name="one_default_search_profile"),
        ]


class CompanyPreferenceKind(models.TextChoices):
    TARGET = "target"
    EXCLUDED = "excluded"


class CompanyPreference(OwnedModel):
    """Target or excluded company. search_profile=None applies to every search profile."""

    search_profile = models.ForeignKey(
        CareerSearchProfile, null=True, blank=True, on_delete=models.CASCADE, related_name="company_preferences"
    )
    kind = models.CharField(max_length=10, choices=CompanyPreferenceKind.choices)
    name = models.CharField(max_length=150)
    normalized_name = models.CharField(max_length=150, editable=False)
    reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "search_profile", "kind", "normalized_name"], name="unique_company_preference"
            )
        ]


class AutomationScope(models.TextChoices):
    SCHEDULED_DISCOVERY = "scheduled_discovery", "Run saved job searches on a schedule"
    DOCUMENT_PREPARATION = "document_preparation", "Prepare tailored documents without asking each time"
    OUTREACH_DRAFTS = "outreach_drafts", "Draft recruiter messages (never sent automatically)"
    EMAIL_ALERT_INGESTION = "email_alert_ingestion", "Read job-alert emails from a connected inbox"
    BROWSER_AUTOFILL = "browser_autofill", "Let the browser extension fill application forms"
    AUTO_SUBMIT = "auto_submit", "Submit applications without per-application approval"


# Scopes that cannot be granted in the current release. Submission always needs per-application approval.
UNAVAILABLE_SCOPES = {AutomationScope.AUTO_SUBMIT}


class UserAutomationPermission(OwnedModel):
    scope = models.CharField(max_length=32, choices=AutomationScope.choices)
    granted = models.BooleanField(default=False)
    granted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner", "scope"], name="unique_automation_scope")]
