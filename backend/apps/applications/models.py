"""Job applications: what was prepared, what the user approved, and what the user says happened.

Every row is owned by one user. The job's identity is copied onto the application so duplicate
detection and history keep working after a listing is merged or deleted.
"""

from __future__ import annotations

from typing import Any

from django.db import models
from django.db.models import Q

from apps.core.models import OwnedModel, OwnedQuerySet

from . import state

STATUS_CHOICES = [(s, s) for s in state.STATUSES]

_WRITE_ERROR = "Statuses are only written by apps.applications.transitions."


class GuardedQuerySet(OwnedQuerySet):
    """Refuses bulk status writes. ``transitions`` uses the unguarded base manager."""

    def update(self, **kwargs: Any) -> int:
        if "status" in kwargs:
            raise RuntimeError(_WRITE_ERROR)
        return super().update(**kwargs)

    def bulk_update(self, objs: Any, fields: Any, *args: Any, **kwargs: Any) -> int:
        if "status" in fields:
            raise RuntimeError(_WRITE_ERROR)
        return super().bulk_update(objs, fields, *args, **kwargs)

    def bulk_create(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(_WRITE_ERROR)


class GuardedStatusModel(OwnedModel):
    """A save never writes ``status`` of a stored row, so an out-of-date instance cannot restore one."""

    objects = GuardedQuerySet.as_manager()
    _via_transitions = False

    class Meta:
        abstract = True

    def _may_insert(self) -> bool:
        return self._via_transitions

    @classmethod
    def from_db(cls, db: Any, field_names: Any, values: Any) -> Any:
        instance = super().from_db(db, field_names, values)
        instance._stored_status = instance.__dict__.get("status")
        return instance

    def save(self, *args: Any, **kwargs: Any) -> None:
        stored = getattr(self, "_stored_status", None)
        if self._state.adding:
            if not self._may_insert():
                raise RuntimeError(_WRITE_ERROR)
        else:
            if stored is not None and stored != self.status:  # type: ignore[attr-defined]
                raise RuntimeError(_WRITE_ERROR)
            fields = kwargs.get("update_fields")
            if fields is None:
                fields = [f.attname for f in self._meta.concrete_fields if not f.primary_key]
            kwargs["update_fields"] = [f for f in fields if f != "status"]
        super().save(*args, **kwargs)
        self._stored_status = self.status  # type: ignore[attr-defined]

    def refresh_from_db(self, *args: Any, **kwargs: Any) -> None:
        super().refresh_from_db(*args, **kwargs)
        self._stored_status = self.status  # type: ignore[attr-defined]


class Readiness(models.TextChoices):
    NOT_PREPARED = "not_prepared"
    NEEDS_INPUT = "needs_input"
    BLOCKED = "blocked"
    READY = "ready_for_review"


class JobApplication(GuardedStatusModel):
    job = models.ForeignKey("jobs.JobListing", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reference = models.CharField(max_length=20)
    # Identity and location of the job when the application was created.
    job_title = models.CharField(max_length=300)
    company_name = models.CharField(max_length=200)
    location_text = models.CharField(max_length=300, blank=True)
    canonical_url = models.CharField(max_length=2048, blank=True)
    ats_job_key = models.CharField(max_length=200, blank=True)
    company_key = models.CharField(max_length=200, blank=True)
    title_key = models.CharField(max_length=300, blank=True)
    location_key = models.CharField(max_length=300, blank=True)
    source = models.CharField(max_length=40, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=state.SHORTLISTED)
    channel = models.CharField(max_length=30, default="employer_site")
    application_url = models.URLField(max_length=2048, blank=True)
    job_snapshot = models.JSONField(default=dict, blank=True)
    criteria_snapshot = models.JSONField(default=dict, blank=True)  # preferences used for hard filters
    approved_snapshot = models.JSONField(null=True, blank=True)  # exactly what the last approval covered
    resume_version = models.ForeignKey(
        "resumes.ResumeVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resume_generation = models.ForeignKey(
        "resumes.ResumeGeneration", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    workflow = models.ForeignKey(
        "agents.AgentWorkflow", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    match_score = models.PositiveSmallIntegerField(null=True, blank=True)
    readiness = models.CharField(max_length=20, choices=Readiness.choices, default=Readiness.NOT_PREPARED)
    quality = models.JSONField(null=True, blank=True)
    preparation_error = models.CharField(max_length=500, blank=True)
    duplicate_warning = models.CharField(max_length=300, blank=True)
    preparing_started_at = models.DateTimeField(null=True, blank=True)
    # The lease of the one preparation allowed to write (see preparation.py).
    preparation_token = models.CharField(max_length=80, blank=True)
    preparation_lease_expires_at = models.DateTimeField(null=True, blank=True)
    preparation_attempts = models.PositiveSmallIntegerField(default=0)
    preparation_options = models.JSONField(default=dict, blank=True)  # tone and length, for restarts
    prepared_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    next_followup_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)
    user_notes = models.TextField(max_length=5000, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["owner", "status"]),
            models.Index(fields=["owner", "canonical_url"]),
            models.Index(fields=["owner", "ats_job_key"]),
            models.Index(fields=["owner", "company_key", "title_key"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "job"],
                condition=Q(job__isnull=False) & ~Q(status__in=[state.WITHDRAWN, state.REJECTED]),
                name="one_active_application_per_job",
            ),
            models.UniqueConstraint(fields=["owner", "reference"], name="unique_application_reference"),
        ]

    def _may_insert(self) -> bool:
        return self.status == state.SHORTLISTED


class CoverLetter(OwnedModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="cover_letters")
    version = models.PositiveIntegerField()
    text = models.TextField(max_length=5000)
    tone = models.CharField(max_length=16)
    length = models.CharField(max_length=10)
    source = models.CharField(max_length=10)  # template | llm | user
    quality_passed = models.BooleanField(default=False)
    findings = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["-version"]
        constraints = [models.UniqueConstraint(fields=["application", "version"], name="unique_cover_letter_version")]


class DocumentType(models.TextChoices):
    RESUME = "resume"
    COVER_LETTER = "cover_letter"


class ApplicationDocument(OwnedModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="documents")
    type = models.CharField(max_length=16, choices=DocumentType.choices)
    version = models.PositiveIntegerField()
    status = models.CharField(max_length=10, default="draft")  # draft | approved
    checksum = models.CharField(max_length=64)
    resume_version = models.ForeignKey(
        "resumes.ResumeVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    generation = models.ForeignKey(
        "resumes.ResumeGeneration", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    cover_letter = models.ForeignKey(CoverLetter, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["type", "version"]
        constraints = [
            models.UniqueConstraint(fields=["application", "type", "version"], name="unique_application_document")
        ]


class ApplicationQuestion(OwnedModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="questions")
    key = models.CharField(max_length=60)
    label = models.CharField(max_length=500)
    field_type = models.CharField(max_length=10)
    required = models.BooleanField(default=False)
    sensitive = models.BooleanField(default=False)
    options = models.JSONField(default=list, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "created_at"]
        constraints = [models.UniqueConstraint(fields=["application", "key"], name="unique_application_question")]


class ApplicationAnswer(OwnedModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="answers")
    question = models.OneToOneField(ApplicationQuestion, on_delete=models.CASCADE, related_name="answer")
    text = models.TextField(max_length=5000, blank=True)
    source = models.CharField(max_length=20, default="none")  # verified_profile | user | none
    classification = models.CharField(max_length=40)
    requires_confirmation = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    user_edited = models.BooleanField(default=False)  # typed or confirmed by the user: never overwritten
    verified_fact_ids = models.JSONField(default=list, blank=True)


class ApprovalStatus(models.TextChoices):
    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"
    INVALIDATED = "invalidated"
    USED = "used"


class ApplicationApproval(GuardedStatusModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="approvals")
    status = models.CharField(max_length=12, choices=ApprovalStatus.choices, default=ApprovalStatus.ACTIVE)
    checksum = models.CharField(max_length=64)
    document_versions = models.JSONField(default=list)
    approved_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True)  # why it stopped being active

    class Meta:
        ordering = ["-approved_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["application"], condition=Q(status="active"), name="one_active_approval_per_application"
            )
        ]


class ApplicationSubmissionAttempt(GuardedStatusModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="submission_attempts")
    approval = models.ForeignKey(
        ApplicationApproval, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    attempt_number = models.PositiveIntegerField()
    channel = models.CharField(max_length=30)
    status = models.CharField(max_length=20)  # in_progress | confirmed | unconfirmed | failed
    idempotency_key = models.CharField(max_length=100)
    attempted_at = models.DateTimeField()
    confirmation_reference = models.CharField(max_length=200, blank=True)
    failure_message = models.CharField(max_length=300, blank=True)
    # Reported by the user after the approval it is recorded against had ended.
    retrospective = models.BooleanField(default=False)

    class Meta:
        ordering = ["attempt_number"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "idempotency_key"], name="unique_submission_idempotency_key")
        ]


class ApplicationDuplicateDecision(OwnedModel):
    """The user's statement that two possibly duplicate applications are for different vacancies.

    One row per pair, stored with the smaller id first. It never hides a strong match."""

    first = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="+")
    second = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="+")

    class Meta:
        ordering = ["created_at"]
        constraints = [models.UniqueConstraint(fields=["first", "second"], name="unique_duplicate_decision_pair")]


class ApplicationStatusHistory(OwnedModel):
    application = models.ForeignKey(JobApplication, on_delete=models.CASCADE, related_name="history")
    previous_status = models.CharField(max_length=24, null=True, blank=True)
    new_status = models.CharField(max_length=24)
    change_source = models.CharField(max_length=8)  # user | agent | system
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["created_at"]
