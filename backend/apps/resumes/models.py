"""Uploaded resumes. Original files are immutable; each upload is a new ResumeVersion."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from apps.core.models import OwnedModel, SoftDeleteModel


class ResumeKind(models.TextChoices):
    UPLOADED = "uploaded"
    TAILORED = "tailored"  # holds accepted tailored versions for one job (Phase 4)


class Resume(OwnedModel, SoftDeleteModel):
    title = models.CharField(max_length=120)
    is_master = models.BooleanField(default=False)
    kind = models.CharField(max_length=10, choices=ResumeKind.choices, default=ResumeKind.UPLOADED)
    job = models.ForeignKey("jobs.JobListing", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-is_master", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner"], condition=Q(is_master=True, deleted_at__isnull=True), name="one_master_resume"
            )
        ]


class VersionKind(models.TextChoices):
    ORIGINAL_UPLOAD = "original_upload"
    TAILORED = "tailored"  # an accepted ResumeGeneration rendered to PDF (Phase 4); never extracted


class ScanStatus(models.TextChoices):
    CLEAN = "clean"
    SCAN_SKIPPED = "scan_skipped"


class ExtractionStatus(models.TextChoices):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ResumeVersion(OwnedModel):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="versions")
    version_number = models.PositiveIntegerField()
    kind = models.CharField(max_length=20, choices=VersionKind.choices, default=VersionKind.ORIGINAL_UPLOAD)
    storage_key = models.CharField(max_length=255)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    scan_status = models.CharField(max_length=16, choices=ScanStatus.choices)
    extraction_status = models.CharField(
        max_length=16, choices=ExtractionStatus.choices, default=ExtractionStatus.PENDING
    )
    extraction_error_code = models.CharField(max_length=64, blank=True)
    extraction_attempts = models.PositiveSmallIntegerField(default=0)
    extracted_text = models.TextField(blank=True)
    extraction_result = models.JSONField(null=True, blank=True)
    extraction_warnings = models.JSONField(default=list, blank=True)
    extractor_version = models.CharField(max_length=32, blank=True)
    page_count = models.PositiveSmallIntegerField(null=True, blank=True)
    extracted_at = models.DateTimeField(null=True, blank=True)
    facts_imported = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-version_number"]
        indexes = [models.Index(fields=["owner", "sha256"])]
        constraints = [models.UniqueConstraint(fields=["resume", "version_number"], name="unique_resume_version")]


# Phase 4: tailoring ------------------------------------------------------------------------------


class GenerationStatus(models.TextChoices):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    BLOCKED = "blocked"  # computed, but a blocking quality gate failed


class GenerationDecision(models.TextChoices):
    REUSE_ORIGINAL = "reuse_original"
    TAILORED = "tailored"


class ResumeGeneration(OwnedModel):
    """One tailoring run of the master document for one job.

    The quality report is a JSON column rather than its own table: it is recomputed on every revert or
    restore and on accept, and nothing queries inside it.
    """

    job = models.ForeignKey("jobs.JobListing", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    search_profile = models.ForeignKey(
        "preferences.CareerSearchProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    workflow = models.ForeignKey(
        "agents.AgentWorkflow", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    base_resume_version = models.ForeignKey(
        ResumeVersion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    profile_version = models.PositiveIntegerField()
    options = models.JSONField(default=dict)  # {"page_limit", "page_size"}
    options_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=GenerationStatus.choices, default=GenerationStatus.PENDING)
    decision = models.CharField(max_length=16, choices=GenerationDecision.choices, blank=True)
    decision_reason = models.TextField(blank=True)
    original_document = models.JSONField(null=True, blank=True)
    document = models.JSONField(null=True, blank=True)
    keyword_coverage = models.JSONField(null=True, blank=True)
    quality = models.JSONField(null=True, blank=True)
    layout = models.JSONField(null=True, blank=True)
    original_layout = models.JSONField(null=True, blank=True)
    job_keywords = models.JSONField(default=dict, blank=True)  # {"required": [...], "preferred": [...]}
    rephrase_findings = models.JSONField(default=list, blank=True)
    provider = models.CharField(max_length=20, blank=True)
    model = models.CharField(max_length=80, blank=True)
    is_mock = models.BooleanField(default=True)
    rephrasing_source = models.CharField(max_length=8, default="none")  # llm | none
    error = models.JSONField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    saved_version = models.ForeignKey(ResumeVersion, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "job"]), models.Index(fields=["owner", "status"])]


class ChangeSource(models.TextChoices):
    LLM = "llm"
    DETERMINISTIC = "deterministic"


class ResumeChange(OwnedModel):
    generation = models.ForeignKey(ResumeGeneration, on_delete=models.CASCADE, related_name="changes")
    order = models.PositiveIntegerField()
    type = models.CharField(max_length=24)
    section = models.CharField(max_length=20, null=True, blank=True)
    target_id = models.CharField(max_length=120, null=True, blank=True)
    before = models.TextField(null=True, blank=True)
    after = models.TextField(null=True, blank=True)
    reason = models.TextField()
    fact_ids = models.JSONField(default=list, blank=True)
    source = models.CharField(max_length=13, choices=ChangeSource.choices, default=ChangeSource.DETERMINISTIC)
    data = models.JSONField(default=dict, blank=True)  # what replay needs: new order or new text
    reverted = models.BooleanField(default=False)
    revertible = models.BooleanField(default=True)

    class Meta:
        ordering = ["order"]
        constraints = [models.UniqueConstraint(fields=["generation", "order"], name="unique_resume_change_order")]
