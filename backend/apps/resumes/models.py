"""Uploaded resumes. Original files are immutable; each upload is a new ResumeVersion."""

from __future__ import annotations

from django.db import models
from django.db.models import Q

from apps.core.models import OwnedModel, SoftDeleteModel


class Resume(OwnedModel, SoftDeleteModel):
    title = models.CharField(max_length=120)
    is_master = models.BooleanField(default=False)

    class Meta:
        ordering = ["-is_master", "-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["owner"], condition=Q(is_master=True, deleted_at__isnull=True), name="one_master_resume"
            )
        ]


class VersionKind(models.TextChoices):
    ORIGINAL_UPLOAD = "original_upload"
    TAILORED = "tailored"  # Phase 4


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
