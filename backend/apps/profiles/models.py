"""Candidate profile and the verified fact base that every generated document must trace back to."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from apps.core.models import OwnedModel, SoftDeleteModel


class ExperienceLevel(models.TextChoices):
    FRESHER = "fresher", "Fresher (under 1 year)"
    EARLY_CAREER = "early_career", "Early career (1 to 3 years)"
    MID_LEVEL = "mid_level", "Mid level (3 to 7 years)"
    SENIOR = "senior", "Senior (7+ years)"


class ValueSource(models.TextChoices):
    DERIVED = "derived", "Derived from resume"
    USER = "user", "Set by user"


ONBOARDING_STEPS = 9


class CandidateProfile(OwnedModel):
    headline = models.CharField(max_length=200, blank=True)
    location = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=32, blank=True)
    experience_level = models.CharField(max_length=16, choices=ExperienceLevel.choices, blank=True)
    experience_level_source = models.CharField(max_length=8, choices=ValueSource.choices, blank=True)
    experience_level_reason = models.CharField(max_length=255, blank=True)
    resume_page_limit = models.PositiveSmallIntegerField(null=True, blank=True)
    onboarding_step = models.PositiveSmallIntegerField(default=1)
    onboarding_completed_at = models.DateTimeField(null=True, blank=True)
    current_version = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["owner"], name="one_candidate_profile_per_user")]


class FactType(models.TextChoices):
    CONTACT_NAME = "contact_name"
    CONTACT_EMAIL = "contact_email"
    CONTACT_PHONE = "contact_phone"
    LINK = "link"
    SUMMARY = "summary"
    SKILL = "skill"
    EXPERIENCE = "experience"
    PROJECT = "project"
    EDUCATION = "education"
    CERTIFICATION = "certification"
    ACHIEVEMENT = "achievement"


class FactStatus(models.TextChoices):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    REJECTED = "rejected"


class FactOrigin(models.TextChoices):
    RESUME_EXTRACTION = "resume_extraction"
    USER_ENTRY = "user_entry"


class VerifiedProfessionalFact(OwnedModel, SoftDeleteModel):
    """One claim about the candidate. Only status=verified facts may be used in generated content."""

    fact_type = models.CharField(max_length=24, choices=FactType.choices)
    status = models.CharField(max_length=16, choices=FactStatus.choices, default=FactStatus.UNVERIFIED)
    origin = models.CharField(max_length=24, choices=FactOrigin.choices)
    payload = models.JSONField()
    fingerprint = models.CharField(max_length=64)
    source_resume_version = models.ForeignKey(
        "resumes.ResumeVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="facts"
    )
    source_span = models.JSONField(null=True, blank=True)
    issues = models.JSONField(default=list, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["fact_type", "sort_order", "created_at"]
        indexes = [models.Index(fields=["owner", "status", "fact_type"])]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "fingerprint"], condition=Q(deleted_at__isnull=True), name="unique_live_fact"
            )
        ]


class ProfileVersion(OwnedModel):
    """Immutable snapshot of the verified fact base, written whenever it changes."""

    version = models.PositiveIntegerField()
    reason = models.CharField(max_length=64)
    snapshot = models.JSONField()

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["owner", "version"], name="unique_profile_version")]
