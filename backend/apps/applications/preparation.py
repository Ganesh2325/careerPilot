"""Preparing an application package: resume, standard questions, cover letter, quality checks.

The API and the agents call the same three steps. Each step is safe to repeat: answers the user
typed or confirmed and cover letters the user edited are kept. Nothing here approves or submits.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from ai.prompts import load_prompt, structured_block, system_instruction, untrusted_block
from ai.schemas.contracts import COVER_LETTER_SCHEMA
from ai.schemas.validate import validate as validate_schema
from apps.core.background import run_in_background
from apps.core.exceptions import DomainError
from apps.jobs.models import JobListing, ListingStatus
from apps.resumes import generation as resume_service
from apps.resumes.models import GenerationStatus, Resume

from . import duplicates, services, state
from .cover_letter import (
    LENGTHS,
    TONES,
    LetterContext,
    letter_mentions_role_and_company,
    template_letter,
    validate_letter,
)
from .facts import letter_context, standard_values
from .models import ApplicationAnswer, ApplicationQuestion, ApprovalStatus, JobApplication
from .questions import STANDARD_QUESTIONS

logger = logging.getLogger(__name__)

STALE_PREPARATION = timedelta(minutes=10)
LETTER_OUTPUT_TOKENS = 800


def _check_job(application: JobApplication) -> None:
    job = JobListing.objects.for_user(application.owner).filter(pk=application.job_id).first()
    if job is None:
        raise DomainError("job_unavailable", "The job listing no longer exists.", status_code=409)
    if job.status == ListingStatus.CLOSED:
        raise DomainError("job_closed", "This job is closed.", status_code=409)
    found = duplicates.find_conflicts(application.owner, duplicates.identity_of(job), exclude=application.pk)
    if found.already_applied is not None:
        raise DomainError(
            "already_applied",
            f"You already applied to this job ({found.already_applied.reference}).",
            status_code=409,
        )
    application.duplicate_warning = found.warning


def is_stale(application: JobApplication) -> bool:
    """A preparation that never finished (the worker stopped) may be started again."""
    started = application.preparing_started_at
    return started is None or started < timezone.now() - STALE_PREPARATION


def begin(user: Any, application_id: Any, *, source: str = services.USER_SOURCE) -> JobApplication:
    """Move to ``preparing``. An existing approval stops applying."""
    services.refresh(services.get_application(user, application_id))
    with transaction.atomic():
        application = services.get_application(user, application_id, lock=True)
        stale = application.status == state.PREPARING and is_stale(application)
        if application.status not in state.PREPARABLE and not stale:
            raise DomainError("invalid_transition", "This application cannot be prepared now.", status_code=409)
        _check_job(application)
        approval = services.active_approval(application)
        if approval is not None:
            services.close_approval(application, approval, ApprovalStatus.INVALIDATED)
        application.approved_at = None
        application.preparing_started_at = timezone.now()
        application.preparation_error = ""
        services.change_status(application, state.PREPARING, source=source, reason="Preparation started.")
    return application


def _attach_resume(application: JobApplication, *, use_tailoring: bool, toolbox: Any, llm_records: Any) -> None:
    user = application.owner
    application.resume_generation = application.resume_version = None
    if not use_tailoring:
        master = Resume.objects.for_user(user).alive().filter(is_master=True).first()
        version = master.versions.order_by("-version_number").first() if master else None
        if version is None:
            raise DomainError("no_resume", "Upload a resume or turn on resume tailoring.", status_code=422)
        application.resume_version = version
        return
    profile = resume_service.get_profile(user)
    generation = (
        resume_service.generations_for(user)
        .filter(
            job_id=application.job_id,
            profile_version=profile.current_version,
            status__in=[GenerationStatus.COMPLETED, GenerationStatus.BLOCKED],
        )
        .order_by("-created_at")
        .first()
    )
    if generation is None:
        generation, _ = resume_service.request_tailoring(
            user,
            job_id=application.job_id,
            workflow=application.workflow,
            inline=True,
            toolbox=toolbox,
            llm_records=llm_records,
        )
    if generation.status == GenerationStatus.FAILED:
        error = generation.error or {}
        raise DomainError(
            str(error.get("code") or "resume_failed"),
            str(error.get("message") or "The resume could not be prepared."),
            status_code=422,
        )
    application.resume_generation = generation
    application.resume_version = generation.saved_version


def _sync_questions(application: JobApplication) -> None:
    values = standard_values(application.owner)
    existing = {q.key: q for q in application.questions.select_related("answer")}
    for order, spec in enumerate(STANDARD_QUESTIONS):
        value = values.get(spec.key)
        question = existing.get(spec.key)
        answer = getattr(question, "answer", None) if question else None
        if answer is not None and answer.user_edited:
            continue
        if spec.only_when_present and value is None:
            if question is not None:
                question.delete()
            continue
        if question is None:
            question = ApplicationQuestion.objects.create(
                owner=application.owner,
                application=application,
                key=spec.key,
                label=spec.label,
                field_type=spec.field_type,
                required=spec.required,
                sensitive=spec.sensitive,
                order=order,
            )
        answer = answer or ApplicationAnswer(owner=application.owner, application=application, question=question)
        answer.text = value.text if value else ""
        answer.source = value.source if value else "none"
        answer.verified_fact_ids = list(value.fact_ids) if value else []
        answer.confirmed_at = None  # CareerPilot never confirms anything for the user
        services.classify(question, answer)
        answer.save()


def prepare_resume_and_answers(
    application: JobApplication, *, use_tailoring: bool = True, toolbox: Any = None, llm_records: Any = None
) -> JobApplication:
    """First step. A resume that cannot be produced is a blocker, not a crash."""
    try:
        _attach_resume(application, use_tailoring=use_tailoring, toolbox=toolbox, llm_records=llm_records)
    except DomainError as exc:
        application.preparation_error = str(exc.detail)[:500]
    with transaction.atomic():
        _sync_questions(application)
        application.prepared_at = timezone.now()
        # Never writes the status: the user may have withdrawn while this was running.
        application.save(
            update_fields=["resume_generation", "resume_version", "preparation_error", "prepared_at", "updated_at"]
        )
    return application


# Cover letter ------------------------------------------------------------------------------------


def _draft_with_llm(
    user: Any, context: LetterContext, *, tone: str, length: str, toolbox: Any, llm_records: Any
) -> str | None:
    """One optional model call. Returns None unless the draft passes every check."""
    from apps.agents import llm
    from apps.agents.models import AgentSettings
    from apps.agents.tools import ToolBox

    if llm.get_provider().is_mock:
        return None
    agent_settings = AgentSettings.objects.for_user(user).first()
    if agent_settings is not None and not agent_settings.llm_explanations_enabled:
        return None
    if toolbox is not None and "llm.generate" not in toolbox.granted:
        return None
    prompt = load_prompt("cover_letter")
    data = {
        "candidate_name": context.candidate_name,
        "tone": tone,
        "length": length,
        "job_keywords": list(context.keywords),
        "facts": [{"id": f.id, "type": f.type, "text": f.text[:800]} for f in context.facts if f.type != "location"],
    }
    rendered = prompt.render(
        {
            "structured_input": structured_block(data),
            "job": untrusted_block(
                source="job_listing",
                id="role",
                text=f"Role: {context.job_title}\nCompany: {context.company_name}",
                max_chars=600,
            ),
        }
    )
    tools = toolbox or ToolBox(user=user, workflow=None, granted={"llm.generate"})
    if tools.call("llm.budget") < llm.estimate_tokens(system_instruction(prompt) + rendered) + LETTER_OUTPUT_TOKENS:
        return None
    result, call_record, _error = tools.call("llm.generate", prompt=prompt, rendered=rendered)
    text = None
    if result is not None and not result.is_mock:
        if not validate_schema(result.output, COVER_LETTER_SCHEMA):
            draft = str(result.output["text"]).strip()
            problems = validate_letter(draft, context, strict=True)
            problems += letter_mentions_role_and_company(draft, context.job_title, context.company_name)
            if not problems:
                text = draft
        if text is None:
            call_record.status = "rejected_by_qa"
    if llm_records is not None:
        llm_records.append(call_record)
    else:
        llm.record(user=user, workflow=None, task=None, agent_name="cover_letter", records=[call_record])
    return text


def write_cover_letter(
    application: JobApplication,
    *,
    tone: str | None = None,
    length: str | None = None,
    regenerate: bool = False,
    toolbox: Any = None,
    llm_records: Any = None,
) -> JobApplication:
    """Second step. Keeps an existing letter unless asked to regenerate (or the job facts changed it)."""
    latest = services.latest_letter(application)
    explicit = regenerate or tone is not None or length is not None
    if latest is not None and not explicit and (latest.source == "user" or latest.quality_passed):
        context = letter_context(application.owner, application)
        if latest.source == "user" or not validate_letter(latest.text, context):
            return application
    tone = tone if tone in TONES else (latest.tone if latest else "professional")
    length = length if length in LENGTHS else (latest.length if latest else "standard")
    context = letter_context(application.owner, application)
    if not context.facts or not context.candidate_name:
        return application
    draft = _draft_with_llm(
        application.owner, context, tone=tone, length=length, toolbox=toolbox, llm_records=llm_records
    )
    services.store_letter(
        application,
        text=draft or template_letter(context, tone=tone, length=length),
        tone=tone,
        length=length,
        source="llm" if draft else "template",
    )
    return application


def finish(application: JobApplication, *, source: str = services.SYSTEM_SOURCE) -> JobApplication:
    """Third step: quality checks, then the approval queue when everything passes."""
    return services.revalidate(application, source=source)


def fail(application: JobApplication, message: str) -> None:
    with transaction.atomic():
        current = services.get_application(application.owner, application.pk, lock=True)
        if current.status != state.PREPARING:
            return
        current.preparation_error = message[:500]
        services.change_status(current, state.FAILED, source=services.SYSTEM_SOURCE, reason=message)


# API entry points ----------------------------------------------------------------------------------


def request_preparation(
    user: Any, application_id: Any, *, tone: str | None = None, length: str | None = None
) -> JobApplication:
    application = begin(user, application_id)
    owner_id, app_id = str(user.pk), str(application.pk)

    def enqueue() -> None:
        from .tasks import prepare_application

        run_in_background(prepare_application.delay, owner_id, app_id, tone, length)

    transaction.on_commit(enqueue)
    application.refresh_from_db()
    return application


def run_preparation(owner_id: str, application_id: str, tone: str | None, length: str | None) -> None:
    application = JobApplication.objects.select_related("owner").filter(pk=application_id, owner_id=owner_id).first()
    if application is None or application.status != state.PREPARING:
        return
    try:
        prepare_resume_and_answers(application)
        write_cover_letter(application, tone=tone, length=length)
        finish(application)
    except DomainError as exc:
        fail(application, str(exc.detail))
    except Exception:
        logger.exception("Application preparation crashed", extra={"application_id": application_id})
        fail(application, "The application could not be prepared. Try again.")


def regenerate_cover_letter(
    user: Any, application_id: Any, *, tone: str | None = None, length: str | None = None
) -> JobApplication:
    application = services.editable(user, application_id)
    write_cover_letter(application, tone=tone, length=length, regenerate=True)
    return services.revalidate(application, source=services.USER_SOURCE)
