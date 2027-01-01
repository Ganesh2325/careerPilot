"""Resume upload, extraction, and deletion."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import timedelta
from pathlib import PurePath
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from apps.accounts.models import ConsentPurpose
from apps.accounts.services import has_consent
from apps.accounts.tasks import delete_stored_files
from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.profiles.models import FactOrigin, FactStatus, VerifiedProfessionalFact
from apps.profiles.services import import_extracted_facts

from .extraction import EXTRACTOR_VERSION, ExtractionError, FileValidationError, process_resume
from .extraction.file_validation import detect_resume_file
from .models import ExtractionStatus, Resume, ResumeKind, ResumeVersion, ScanStatus, VersionKind
from .scanning import ScanUnavailable, scan_bytes

logger = logging.getLogger(__name__)

SOFT_DELETE_RETENTION = timedelta(days=30)
MAX_EXTRACTION_ATTEMPTS = 3


def get_resume(user: Any, resume_id: Any) -> Resume:
    resume = Resume.objects.for_user(user).alive().filter(pk=resume_id).first()
    if resume is None:
        raise DomainError("not_found", "Resume not found.", status_code=status.HTTP_404_NOT_FOUND)
    return resume


def get_version(user: Any, version_id: Any) -> ResumeVersion:
    version = (
        ResumeVersion.objects.for_user(user)
        .filter(pk=version_id, resume__deleted_at__isnull=True)
        .select_related("resume")
        .first()
    )
    if version is None:
        raise DomainError("not_found", "Resume version not found.", status_code=status.HTTP_404_NOT_FOUND)
    return version


def _safe_filename(name: str) -> str:
    base = PurePath(name.replace("\\", "/")).name
    cleaned = "".join(ch if ch.isalnum() or ch in " ._-()" else "_" for ch in base).strip(" .")
    return cleaned[:200] or "resume"


def upload_resume(user: Any, *, data: bytes, filename: str, resume_id: Any = None) -> tuple[ResumeVersion, bool]:
    """Validate, scan, and store an upload. Returns (version, created). Same bytes twice -> same version."""
    if not has_consent(user, ConsentPurpose.RESUME_PROCESSING):
        raise DomainError(
            "consent_required", "Allow resume processing in privacy settings to upload a resume.", status_code=403
        )
    try:
        detected = detect_resume_file(data, filename, max_bytes=settings.RESUME_MAX_UPLOAD_BYTES)
    except FileValidationError as exc:
        raise DomainError(exc.code, str(exc), status_code=status.HTTP_422_UNPROCESSABLE_ENTITY) from exc

    digest = hashlib.sha256(data).hexdigest()
    duplicate = (
        ResumeVersion.objects.for_user(user)
        .filter(sha256=digest, resume__deleted_at__isnull=True, kind=VersionKind.ORIGINAL_UPLOAD)
        .first()
    )
    if duplicate is not None:
        return duplicate, False

    try:
        scan = scan_bytes(data)
    except ScanUnavailable as exc:
        raise DomainError(
            "scan_unavailable", "Upload scanning is temporarily unavailable. Try again.", status_code=503
        ) from exc
    if scan.status == "infected":
        record("resume.upload_blocked_malware", actor=user, signature=scan.signature)
        raise DomainError("malware_detected", "The file failed the malware scan and was not stored.", status_code=422)

    safe_name = _safe_filename(filename)
    key = f"users/{user.pk}/resumes/{uuid.uuid4().hex}.{detected.kind.value}"
    stored_key = default_storage.save(key, ContentFile(data))
    try:
        with transaction.atomic():
            if resume_id is not None:
                resume = Resume.objects.select_for_update().get(pk=get_resume(user, resume_id).pk)
                if resume.kind == ResumeKind.TAILORED:
                    raise DomainError(
                        "tailored_resume",
                        "Tailored resumes only hold generated versions. Upload the file as a new resume.",
                        status_code=409,
                    )
                number = (
                    resume.versions.order_by("-version_number").values_list("version_number", flat=True).first() or 0
                ) + 1
            else:
                has_master = Resume.objects.for_user(user).alive().filter(is_master=True).exists()
                resume = Resume.objects.create(
                    owner=user, title=PurePath(safe_name).stem[:120], is_master=not has_master
                )
                number = 1
            version = ResumeVersion.objects.create(
                owner=user,
                resume=resume,
                version_number=number,
                storage_key=stored_key,
                original_filename=safe_name,
                content_type=detected.mime_type,
                size_bytes=detected.size,
                sha256=digest,
                scan_status=ScanStatus.CLEAN if scan.status == "clean" else ScanStatus.SCAN_SKIPPED,
            )
            record("resume.uploaded", actor=user, target=version, size=detected.size, kind=detected.kind.value)
            transaction.on_commit(lambda: _enqueue_extraction(version.pk))
    except (IntegrityError, DomainError):
        default_storage.delete(stored_key)
        raise
    return version, True


def _enqueue_extraction(version_id: Any) -> None:
    from .tasks import extract_resume_version

    extract_resume_version.delay(str(version_id))


def request_reextraction(user: Any, version_id: Any) -> ResumeVersion:
    version = get_version(user, version_id)
    if version.kind == VersionKind.TAILORED:
        raise DomainError(
            "not_extractable", "Tailored resumes are generated from your facts, not extracted.", status_code=409
        )
    if version.extraction_status == ExtractionStatus.PROCESSING:
        raise DomainError("extraction_in_progress", "Extraction is already running.", status_code=409)
    version.extraction_status, version.extraction_error_code, version.extraction_attempts = (
        ExtractionStatus.PENDING,
        "",
        0,
    )
    version.save(update_fields=["extraction_status", "extraction_error_code", "extraction_attempts", "updated_at"])
    transaction.on_commit(lambda: _enqueue_extraction(version.pk))
    return version


def run_extraction(version_id: Any) -> None:
    """Worker entry point. Idempotent: a completed or in-progress version is left alone."""
    with transaction.atomic():
        version = (
            ResumeVersion.objects.select_for_update(of=("self",)).select_related("owner").filter(pk=version_id).first()
        )
        if version is None or version.extraction_status in (ExtractionStatus.COMPLETED, ExtractionStatus.PROCESSING):
            return
        if version.kind == VersionKind.TAILORED:
            # Generated from verified facts: never extracted and never imported back as facts.
            return
        version.extraction_status = ExtractionStatus.PROCESSING
        version.extraction_attempts += 1
        version.save(update_fields=["extraction_status", "extraction_attempts", "updated_at"])

    try:
        with default_storage.open(version.storage_key, "rb") as handle:
            data = handle.read()
        result = process_resume(data, version.original_filename)
    except (FileValidationError, ExtractionError) as exc:
        _fail(version, exc.code)
        return
    except OSError:
        retry = version.extraction_attempts < MAX_EXTRACTION_ATTEMPTS
        _fail(version, "storage_unavailable", status=ExtractionStatus.PENDING if retry else ExtractionStatus.FAILED)
        if retry:
            raise
        return
    except Exception:
        logger.exception("Resume extraction crashed", extra={"resume_version_id": str(version.pk)})
        _fail(version, "internal_error")
        return

    with transaction.atomic():
        payload = result.profile.to_dict()
        version.extracted_text = result.text.text
        version.extraction_result = payload
        version.extraction_warnings = [*result.text.warnings, *(w["code"] for w in payload["warnings"])]
        version.extractor_version = EXTRACTOR_VERSION
        version.page_count = result.text.page_count
        version.extraction_status = ExtractionStatus.COMPLETED
        version.extraction_error_code = ""
        version.extracted_at = timezone.now()
        version.facts_imported = import_extracted_facts(version.owner, resume_version=version, extracted=payload)
        version.save()
        record("resume.extracted", actor=version.owner, target=version, facts=version.facts_imported)


def _fail(version: ResumeVersion, code: str, *, status: str = ExtractionStatus.FAILED) -> None:
    version.extraction_status, version.extraction_error_code = status, code
    version.save(update_fields=["extraction_status", "extraction_error_code", "updated_at"])
    record("resume.extraction_failed", actor=version.owner, target=version, code=code)


@transaction.atomic
def update_resume(user: Any, resume_id: Any, *, title: str | None = None, is_master: bool | None = None) -> Resume:
    resume = get_resume(user, resume_id)
    if is_master and resume.kind == ResumeKind.TAILORED:
        raise DomainError(
            "cannot_be_master", "A tailored resume cannot be the master resume.", status_code=status.HTTP_409_CONFLICT
        )
    if title is not None:
        resume.title = title
    if is_master:
        Resume.objects.for_user(user).alive().exclude(pk=resume.pk).update(is_master=False)
        resume.is_master = True
    resume.save()
    return resume


@transaction.atomic
def delete_resume(user: Any, resume_id: Any, *, permanent: bool = False) -> None:
    """Soft delete (purged after 30 days) or permanent delete. Verified facts stay; unreviewed ones go."""
    resume = get_resume(user, resume_id)
    from apps.applications.services import lock_applications_using

    lock_applications_using(resume_id=resume.pk)
    VerifiedProfessionalFact.objects.for_user(user).alive().filter(
        source_resume_version__resume=resume, origin=FactOrigin.RESUME_EXTRACTION, status=FactStatus.UNVERIFIED
    ).update(deleted_at=timezone.now())
    record("resume.deleted", actor=user, target=resume, permanent=permanent)
    if permanent:
        _purge(resume)
    else:
        resume.soft_delete()
        if resume.is_master:
            resume.is_master = False
            resume.save(update_fields=["is_master"])


def _purge(resume: Resume) -> None:
    from apps.applications.services import lock_applications_using

    lock_applications_using(resume_id=resume.pk)
    keys = list(resume.versions.values_list("storage_key", flat=True))
    resume.delete()
    transaction.on_commit(lambda: delete_stored_files.delay(keys))


def purge_deleted_resumes(now: Any = None) -> int:
    cutoff = (now or timezone.now()) - SOFT_DELETE_RETENTION
    count = 0
    for resume in Resume.objects.filter(deleted_at__lt=cutoff):
        with transaction.atomic():
            _purge(resume)
        count += 1
    return count


STUCK_AFTER = timedelta(minutes=10)


def recover_stuck_extractions(now: Any = None) -> int:
    """Requeue versions left in PROCESSING by a crashed worker (acks_late redelivery is the first line)."""
    cutoff = (now or timezone.now()) - STUCK_AFTER
    stuck = list(
        ResumeVersion.objects.filter(extraction_status=ExtractionStatus.PROCESSING, updated_at__lt=cutoff).values_list(
            "pk", flat=True
        )
    )
    for version_id in stuck:
        updated = ResumeVersion.objects.filter(pk=version_id, extraction_status=ExtractionStatus.PROCESSING).update(
            extraction_status=ExtractionStatus.PENDING
        )
        if updated:
            transaction.on_commit(lambda vid=version_id: _enqueue_extraction(vid))
    return len(stuck)
