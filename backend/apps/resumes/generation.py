"""Resume tailoring service: master document, generations, revert/restore, accept, and exports.

Every function takes the acting user and reads through ``for_user``. The API (``generation_api.py``),
the Celery task, and the orchestrator's ``resume_tailoring`` agent all call these functions, so the
truthfulness rules live in one place:

- only verified, non-deleted facts reach a document (``verified_facts``);
- tailoring only reorders or removes master content (``tailoring.tailor``), and LLM rewrites must pass
  the deterministic validator (``tailoring.rephrase``) and are re-checked by the gates;
- the uploaded file and its ResumeVersion are never touched: accepting writes a new
  ``ResumeVersion(kind=tailored)`` with a freshly rendered PDF.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone
from rest_framework import status as http_status

from ai.prompts import load_prompt, structured_block, system_instruction
from ai.schemas.contracts import RESUME_REWRITES_SCHEMA
from ai.schemas.validate import validate as validate_schema
from apps.audit.services import record
from apps.core.background import run_in_background
from apps.core.exceptions import DomainError
from apps.profiles.models import CandidateProfile, ExperienceLevel, FactStatus, VerifiedProfessionalFact
from apps.profiles.services import get_profile

from .models import (
    ExtractionStatus,
    GenerationDecision,
    GenerationStatus,
    Resume,
    ResumeChange,
    ResumeGeneration,
    ResumeKind,
    ResumeVersion,
    ScanStatus,
    VersionKind,
)
from .rendering import (
    DOCX_MIME,
    PAGE_SIZES,
    PDF_MIME,
    Layout,
    ResumeDocument,
    fit,
    render_docx,
    render_pdf,
    render_text,
)
from .tailoring import (
    Change,
    Fact,
    GateInput,
    JobKeywords,
    Master,
    apply_changes,
    apply_rewrites,
    build_master,
    extract_job_keywords,
    keyword_coverage,
    plan_tailoring,
    prompt_data,
    run_gates,
    select_bullets,
    verified_skill_universe,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "resume_tailoring"
REPHRASE_OUTPUT_TOKENS = 600
EXPORT_FORMATS = ("pdf", "docx")
SHORT_PROFILE_LEVELS = ("", ExperienceLevel.FRESHER, ExperienceLevel.EARLY_CAREER)


def _not_found(what: str) -> DomainError:
    return DomainError("not_found", f"{what} not found.", status_code=http_status.HTTP_404_NOT_FOUND)


# Facts and the master document -------------------------------------------------------------------


def verified_facts(user: Any) -> list[Fact]:
    """The user's live facts with status ``verified`` (never unverified, rejected, or deleted ones)."""
    rows = (
        VerifiedProfessionalFact.objects.for_user(user)
        .alive()
        .filter(status=FactStatus.VERIFIED)
        .order_by("sort_order", "created_at")
    )
    return [
        Fact(id=str(r.pk), type=r.fact_type, payload=dict(r.payload or {}), status=r.status, sort_order=n)
        for n, r in enumerate(rows)
    ]


def default_page_limit(profile: CandidateProfile) -> int:
    """User setting first; otherwise one page for freshers, early-career, and unknown levels, else two."""
    if profile.resume_page_limit:
        return int(profile.resume_page_limit)
    return 1 if profile.experience_level in SHORT_PROFILE_LEVELS else 2


def resolve_options(profile: CandidateProfile, *, page_limit: int | None, page_size: str | None) -> dict[str, Any]:
    size = (page_size or settings.RESUME_DEFAULT_PAGE_SIZE or "A4").upper()
    return {
        "page_limit": int(page_limit or default_page_limit(profile)),
        "page_size": size if size in PAGE_SIZES else "A4",
    }


def options_hash(options: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(options, sort_keys=True).encode()).hexdigest()


def is_fresher(profile: CandidateProfile, master: Master) -> bool:
    if profile.experience_level:
        return profile.experience_level == ExperienceLevel.FRESHER
    return master.document.section("experience") is None


def load_master(user: Any, *, page_size: str) -> tuple[Master, CandidateProfile, list[Fact]]:
    profile = get_profile(user)
    facts = verified_facts(user)
    if not facts:
        raise DomainError(
            "no_verified_facts",
            "Verify at least some of your profile before generating a resume.",
            status_code=http_status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    master = build_master(facts, location=profile.location or None, page_size=page_size)
    return master, profile, facts


def master_document(user: Any, *, page_size: str | None = None) -> dict[str, Any]:
    """``GET document/``: the master document with its layout at the default page limit."""
    profile = get_profile(user)
    options = resolve_options(profile, page_limit=None, page_size=page_size)
    master, profile, facts = load_master(user, page_size=options["page_size"])
    layout = fit(master.document, options["page_limit"])
    return {
        "document": master.document.to_dict(),
        "layout": layout.summary(),
        "profile_version": profile.current_version,
        "verified_facts": len(facts),
    }


# Rendering helpers ------------------------------------------------------------------------------


def export_filename(document: ResumeDocument, extension: str) -> str:
    name = re.sub(r"[^A-Za-z0-9]+", "-", document.contact.name or "").strip("-")[:60] or "CareerPilot"
    return f"{name}-resume.{extension}"


def render(document: ResumeDocument, layout: Layout, fmt: str) -> tuple[bytes, str]:
    title = f"{document.contact.name} resume" if document.contact.name else "Resume"
    if fmt == "pdf":
        return render_pdf(layout, title=title, author=document.contact.name), PDF_MIME
    if fmt == "docx":
        data = render_docx(
            document,
            font_size_pt=layout.font_size_pt,
            margin_in=layout.margin_in,
            title=title,
            author=document.contact.name,
        )
        return data, DOCX_MIME
    raise DomainError("invalid_format", "Choose format=pdf or format=docx.")


def export_master(user: Any, fmt: str) -> tuple[bytes, str, str]:
    profile = get_profile(user)
    options = resolve_options(profile, page_limit=None, page_size=None)
    master, _, _ = load_master(user, page_size=options["page_size"])
    layout = fit(master.document, options["page_limit"])
    data, mime = render(master.document, layout, fmt)
    record("resume.document_exported", actor=user, format=fmt, kind="master")
    return data, mime, export_filename(master.document, fmt)


# Generations ------------------------------------------------------------------------------------


def generations_for(user: Any) -> Any:
    return ResumeGeneration.objects.for_user(user).select_related("job")


def get_generation(user: Any, generation_id: Any) -> ResumeGeneration:
    generation = generations_for(user).filter(pk=generation_id).first()
    if generation is None:
        raise _not_found("Generation")
    return generation


def _master_version(user: Any) -> ResumeVersion | None:
    master = Resume.objects.for_user(user).alive().filter(is_master=True).first()
    return master.versions.order_by("-version_number").first() if master else None


def _provider_fields() -> dict[str, Any]:
    from apps.agents import llm

    provider = llm.get_provider()
    return {"provider": provider.name, "model": provider.model_for("fast"), "is_mock": provider.is_mock}


def request_tailoring(
    user: Any,
    *,
    job_id: Any,
    page_limit: int | None = None,
    page_size: str | None = None,
    force: bool = False,
    workflow: Any = None,
    search_profile: Any = None,
    inline: bool = False,
    toolbox: Any = None,
    llm_records: list[Any] | None = None,
) -> tuple[ResumeGeneration, bool]:
    """Create (or reuse) a generation for one job. Returns (generation, created).

    A completed generation with the same job, profile version, and options is reused unless ``force``.
    ``inline`` runs it in the calling thread (the orchestrator's agent does this so its LLM calls are
    recorded on its task); otherwise a Celery task on the ``agents`` queue runs it after commit.
    """
    from apps.jobs.models import JobListing

    job = JobListing.objects.for_user(user).filter(pk=job_id).first()
    if job is None:
        raise _not_found("Job")
    profile = get_profile(user)
    options = resolve_options(profile, page_limit=page_limit, page_size=page_size)
    load_master(user, page_size=options["page_size"])  # raises no_verified_facts before anything is stored
    digest = options_hash(options)
    if not force:
        existing = (
            generations_for(user)
            .filter(
                job=job,
                profile_version=profile.current_version,
                options_hash=digest,
                status=GenerationStatus.COMPLETED,
            )
            .order_by("-created_at")
            .first()
        )
        if existing is not None:
            return existing, False
    with transaction.atomic():
        generation = ResumeGeneration.objects.create(
            owner=user,
            job=job,
            search_profile=search_profile,
            workflow=workflow,
            base_resume_version=_master_version(user),
            profile_version=profile.current_version,
            options=options,
            options_hash=digest,
            status=GenerationStatus.PENDING,
            **_provider_fields(),
        )
        record("resume.tailoring_requested", actor=user, target=generation, job=str(job.pk), forced=force)
        if not inline:
            generation_id = str(generation.pk)
            transaction.on_commit(lambda: _enqueue(generation_id))
    if inline:
        run_generation(generation.pk, toolbox=toolbox, llm_records=llm_records)
    generation.refresh_from_db()
    return generation, True


def _enqueue(generation_id: str) -> None:
    from .tasks import run_resume_generation

    run_in_background(run_resume_generation.delay, generation_id)


@dataclass
class _Rephrase:
    changes: list[Change]
    findings: list[str]
    note: str = ""


def _rephrase(
    user: Any,
    generation: ResumeGeneration,
    document: ResumeDocument,
    keywords: JobKeywords,
    universe: set[str],
    *,
    toolbox: Any,
    llm_records: list[Any] | None,
) -> _Rephrase:
    """At most one LLM call. The prompt holds only bullet texts with ids and keyword names."""
    from apps.agents import llm
    from apps.agents.models import AgentSettings
    from apps.agents.tools import ToolBox

    if generation.is_mock:
        return _Rephrase([], [], "No AI model is configured (mock provider), so no bullet was rephrased.")
    agent_settings = AgentSettings.objects.for_user(user).first()
    if agent_settings is not None and not agent_settings.llm_explanations_enabled:
        return _Rephrase([], [], "AI writing is turned off in your agent settings, so no bullet was rephrased.")
    if toolbox is not None and "llm.generate" not in toolbox.granted:
        return _Rephrase([], [], "This step may not call the AI model, so no bullet was rephrased.")
    candidates = select_bullets(document, keywords)
    if not candidates:
        return _Rephrase([], [])
    prompt = load_prompt("resume_rephraser")
    rendered = prompt.render({"structured_input": structured_block(prompt_data(candidates, keywords))})
    tools = toolbox or ToolBox(user=user, workflow=None, granted={"llm.generate"})
    needed = llm.estimate_tokens(system_instruction(prompt) + rendered) + REPHRASE_OUTPUT_TOKENS
    if tools.call("llm.budget") < needed:
        return _Rephrase([], [], "The daily AI token budget is spent, so no bullet was rephrased.")
    result, call_record, _error = tools.call("llm.generate", prompt=prompt, rendered=rendered)
    outcome = _Rephrase([], [])
    if result is None:
        outcome.note = "The AI provider could not be reached, so no bullet was rephrased."
    elif validate_schema(result.output, RESUME_REWRITES_SCHEMA):
        outcome.findings.append("The AI rewrites did not match the expected format and were discarded.")
        call_record.status = "rejected_by_qa"
    elif not result.is_mock:
        applied = apply_rewrites(document, result.output, candidates, keywords=keywords, verified_skills=universe)
        outcome = _Rephrase(applied.changes, applied.findings)
        if applied.findings and not applied.changes:
            call_record.status = "rejected_by_qa"
    if llm_records is not None:
        llm_records.append(call_record)  # the orchestrator records it on its task
    else:
        llm.record(user=user, workflow=None, task=None, agent_name=AGENT_NAME, records=[call_record])
    return outcome


def run_generation(generation_id: Any, *, toolbox: Any = None, llm_records: list[Any] | None = None) -> None:
    """Worker entry point. Idempotent: only a pending generation is run."""
    with transaction.atomic():
        generation = (
            ResumeGeneration.objects.select_for_update(of=("self",))
            .select_related("owner", "job")
            .filter(pk=generation_id)
            .first()
        )
        if generation is None or generation.status != GenerationStatus.PENDING:
            return
        generation.status, generation.started_at = GenerationStatus.RUNNING, timezone.now()
        generation.save(update_fields=["status", "started_at", "updated_at"])
    user = generation.owner
    try:
        _compute(generation, toolbox=toolbox, llm_records=llm_records)
    except DomainError as exc:
        _fail(generation, exc.error_code, str(exc.detail))
    except Exception:
        logger.exception("Resume generation crashed", extra={"generation_id": str(generation.pk)})
        _fail(generation, "internal_error", "The resume could not be generated. Try again.")
    else:
        record("resume.tailoring_completed", actor=user, target=generation, decision=generation.decision)


def _fail(generation: ResumeGeneration, code: str, message: str) -> None:
    generation.status, generation.completed_at = GenerationStatus.FAILED, timezone.now()
    generation.error = {"code": code, "message": message[:500]}
    generation.save(update_fields=["status", "completed_at", "error", "updated_at"])


def _compute(generation: ResumeGeneration, *, toolbox: Any, llm_records: list[Any] | None) -> None:
    user, job = generation.owner, generation.job
    if job is None:
        raise DomainError("job_unavailable", "The job was deleted before the resume could be tailored.")
    options = generation.options
    master, profile, facts = load_master(user, page_size=options["page_size"])
    keywords = extract_job_keywords(job.title, job.description_text, job.skills or [])
    limit = int(options["page_limit"])
    result = plan_tailoring(
        master.document,
        keywords,
        limit,
        fit,
        skill_fact_ids=master.skill_fact_ids,
        is_fresher=is_fresher(profile, master),
    )
    changes = list(result.changes)
    findings: list[str] = []
    reason = result.decision_reason
    source = "none"
    if result.decision == GenerationDecision.TAILORED:
        universe = verified_skill_universe(facts)
        rephrased = _rephrase(
            user, generation, result.document, keywords, universe, toolbox=toolbox, llm_records=llm_records
        )
        findings.extend(rephrased.findings)
        if rephrased.changes:
            candidate = apply_changes(master.document, [*changes, *rephrased.changes])
            if fit(candidate, limit).fits or not result.layout.fits:
                changes.extend(rephrased.changes)
                source = "llm"
            else:
                findings.append("AI rewrites were discarded because they made the resume longer than the page limit.")
        if rephrased.note:
            reason += " " + rephrased.note
    gaps = [k for k, _ in keywords.all() if k not in verified_skill_universe(facts)]
    if gaps:
        reason += (
            f" Not in your verified profile, so left out: {', '.join(gaps[:6])}{' and more' if len(gaps) > 6 else ''}."
        )

    with transaction.atomic():
        generation.changes.all().delete()
        ResumeChange.objects.bulk_create(
            [
                ResumeChange(
                    owner=user,
                    generation=generation,
                    order=n,
                    type=c.type,
                    section=c.section,
                    target_id=c.target_id,
                    before=c.before,
                    after=c.after,
                    reason=c.reason[:2000],
                    fact_ids=c.fact_ids,
                    source=c.source,
                    data=c.data,
                    revertible=c.revertible,
                )
                for n, c in enumerate(changes, start=1)
            ]
        )
        generation.decision = result.decision
        generation.decision_reason = reason[:4000]
        generation.original_document = master.document.to_dict()
        generation.original_layout = result.master_layout.summary()
        generation.job_keywords = {"required": list(keywords.required), "preferred": list(keywords.preferred)}
        generation.rephrase_findings = findings
        generation.rephrasing_source = source
        generation.error = None
        recompute(generation, facts=facts, location=profile.location or None)
        generation.completed_at = timezone.now()
        generation.save()


def _changes(generation: ResumeGeneration) -> list[Change]:
    return [
        Change(
            type=c.type,
            section=c.section,
            target_id=c.target_id,
            before=c.before,
            after=c.after,
            reason=c.reason,
            fact_ids=list(c.fact_ids or []),
            source=c.source,
            data=dict(c.data or {}),
            revertible=c.revertible,
            reverted=c.reverted,
        )
        for c in generation.changes.order_by("order")
    ]


def recompute(generation: ResumeGeneration, *, facts: list[Fact] | None = None, location: str | None = None) -> None:
    """Rebuild the document from the stored master plus non-reverted changes, then keywords, gates, and
    layout. Gates use the user's current verified facts. Does not save."""
    user = generation.owner
    if facts is None:
        facts = verified_facts(user)
        location = get_profile(user).location or None
    master = ResumeDocument.from_dict(generation.original_document or {})
    document = apply_changes(master, _changes(generation))
    limit = int(generation.options["page_limit"])
    layout = fit(document, limit)
    keywords = JobKeywords(
        required=tuple(generation.job_keywords.get("required") or ()),
        preferred=tuple(generation.job_keywords.get("preferred") or ()),
    )
    universe = verified_skill_universe(facts)
    coverage = keyword_coverage(keywords, profile_skills=universe, original=master, tailored=document)
    quality = run_gates(
        GateInput(
            document=document,
            master=master,
            facts={f.id: f for f in facts},
            keywords=keywords,
            coverage=coverage,
            layout=layout,
            page_limit=limit,
            location=location,
            rephrase_findings=list(generation.rephrase_findings or []),
        )
    )
    generation.document = document.to_dict()
    generation.keyword_coverage = coverage
    generation.quality = quality
    generation.layout = layout.summary()
    generation.status = GenerationStatus.COMPLETED if quality["passed"] else GenerationStatus.BLOCKED


def _lock_applications(generation_id: Any) -> None:
    from apps.applications.services import lock_applications_using

    lock_applications_using(generation_id=generation_id)


def _editable(user: Any, generation_id: Any) -> ResumeGeneration:
    generation = get_generation(user, generation_id)
    generation = (
        ResumeGeneration.objects.select_for_update(of=("self",)).select_related("owner", "job").get(pk=generation.pk)
    )
    if generation.status not in (GenerationStatus.COMPLETED, GenerationStatus.BLOCKED):
        raise DomainError("not_completed", "This resume has not finished generating.", status_code=409)
    return generation


@transaction.atomic
def set_change_reverted(user: Any, generation_id: Any, change_id: Any, *, reverted: bool) -> ResumeGeneration:
    _lock_applications(generation_id)
    generation = _editable(user, generation_id)
    change = generation.changes.filter(pk=change_id).first()
    if change is None:
        raise _not_found("Change")
    if not change.revertible:
        raise DomainError("not_revertible", "This change cannot be reverted.", status_code=409)
    if change.reverted != reverted:
        change.reverted = reverted
        change.save(update_fields=["reverted", "updated_at"])
        recompute(generation)
        generation.accepted_at = None  # the document no longer equals the saved version
        generation.save()
        record(
            "resume.tailoring_change_reverted" if reverted else "resume.tailoring_change_restored",
            actor=user,
            target=generation,
            change=str(change.pk),
            type=change.type,
        )
    return generation


def _tailored_resume(user: Any, generation: ResumeGeneration) -> Resume:
    job = generation.job
    existing = Resume.objects.for_user(user).alive().filter(kind=ResumeKind.TAILORED, job=job).first() if job else None
    if existing is not None:
        return Resume.objects.select_for_update().get(pk=existing.pk)
    title = f"{job.company_name} – {job.title}" if job else "Tailored resume"
    return Resume.objects.create(owner=user, title=title[:120], is_master=False, kind=ResumeKind.TAILORED, job=job)


def accept_generation(user: Any, generation_id: Any) -> ResumeGeneration:
    """Store the tailored document as a new ``ResumeVersion(kind=tailored)`` (PDF in object storage).

    Gates are re-run against the current verified facts first; a failing block gate refuses the accept.
    """
    with transaction.atomic():
        generation = get_generation(user, generation_id)
        _lock_applications(generation.pk)
        generation = (
            ResumeGeneration.objects.select_for_update(of=("self",))
            .select_related("owner", "job")
            .get(pk=generation.pk)
        )
        if generation.status not in (GenerationStatus.COMPLETED, GenerationStatus.BLOCKED):
            raise DomainError("not_completed", "This resume has not finished generating.", status_code=409)
        if generation.accepted_at and generation.saved_version_id:
            return generation
        recompute(generation)
        generation.save()
    if not (generation.quality or {}).get("passed"):
        raise DomainError(
            "quality_blocked",
            "A blocking quality check failed; fix it before saving this resume.",
            status_code=409,
            details={"gates": [g["key"] for g in generation.quality["gates"] if not g["passed"]]},
        )
    document = ResumeDocument.from_dict(generation.document or {})
    layout = fit(document, int(generation.options["page_limit"]))
    data, mime = render(document, layout, "pdf")
    key = default_storage.save(f"users/{user.pk}/resumes/{uuid.uuid4().hex}.pdf", ContentFile(data))
    try:
        with transaction.atomic():
            generation = ResumeGeneration.objects.select_for_update().get(pk=generation.pk)
            if generation.accepted_at and generation.saved_version_id:  # a concurrent accept won
                default_storage.delete(key)
                return generation
            resume = _tailored_resume(user, generation)
            number = (
                resume.versions.order_by("-version_number").values_list("version_number", flat=True).first() or 0
            ) + 1
            now = timezone.now()
            version = ResumeVersion.objects.create(
                owner=user,
                resume=resume,
                version_number=number,
                kind=VersionKind.TAILORED,
                storage_key=key,
                original_filename=export_filename(document, "pdf"),
                content_type=mime,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                scan_status=ScanStatus.CLEAN,  # generated by us, not uploaded
                extraction_status=ExtractionStatus.COMPLETED,
                extracted_text=render_text(document),
                extraction_result=None,
                page_count=layout.page_count,
                extracted_at=now,
                facts_imported=0,
            )
            generation.accepted_at, generation.saved_version = now, version
            generation.save(update_fields=["accepted_at", "saved_version", "updated_at"])
            record("resume.tailored_accepted", actor=user, target=generation, version=str(version.pk))
    except Exception:
        default_storage.delete(key)
        raise
    return generation


@transaction.atomic
def delete_generation(user: Any, generation_id: Any) -> None:
    generation = get_generation(user, generation_id)
    _lock_applications(generation.pk)
    record("resume.tailoring_deleted", actor=user, target=generation)
    generation.delete()  # an accepted ResumeVersion is a separate row and stays


def export_generation(user: Any, generation_id: Any, fmt: str) -> tuple[bytes, str, str]:
    generation = get_generation(user, generation_id)
    if generation.document is None:
        raise DomainError("not_completed", "This resume has not finished generating.", status_code=409)
    document = ResumeDocument.from_dict(generation.document)
    layout = fit(document, int(generation.options["page_limit"]))
    data, mime = render(document, layout, fmt)
    record("resume.document_exported", actor=user, target=generation, format=fmt, kind="tailored")
    return data, mime, export_filename(document, fmt)


def review(user: Any, generation_ids: list[str]) -> list[dict[str, Any]]:
    """Independent re-check for QA: fact ids used and fresh gate results against current verified facts."""
    out = []
    facts = verified_facts(user)
    verified_ids = {f.id for f in facts}
    location = get_profile(user).location or None
    for generation in generations_for(user).filter(pk__in=generation_ids):
        fresh = ResumeGeneration.objects.get(pk=generation.pk)  # recomputed in memory only, never saved
        if fresh.document is None:
            out.append(
                {
                    "generation_id": str(fresh.pk),
                    "status": fresh.status,
                    "fact_ids": [],
                    "unverified_fact_ids": [],
                    "quality": None,
                }
            )
            continue
        recompute(fresh, facts=facts, location=location)
        used = ResumeDocument.from_dict(fresh.document).fact_ids()
        out.append(
            {
                "generation_id": str(fresh.pk),
                "status": fresh.status,
                "fact_ids": sorted(used),
                "unverified_fact_ids": sorted(used - verified_ids),
                "quality": fresh.quality,
            }
        )
    return out
