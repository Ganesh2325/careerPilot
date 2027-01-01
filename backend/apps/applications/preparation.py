"""Preparing an application package: resume, standard questions, cover letter, quality checks.

The API and the agents call the same three steps. Each step is safe to repeat: answers the user
typed or confirmed and cover letters the user edited are kept. Nothing here approves or submits.

One preparation at a time holds an application's lease (``preparation_token``). Every write checks
the token under the row lock, so a worker that lost the lease, or whose application was withdrawn or
relinked, writes nothing. A lease that expires is restarted by the beat task or when the application
is read, up to ``APPLICATION_PREPARATION_MAX_ATTEMPTS`` times, then the application fails.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, OperationalError, transaction
from django.db.models import Q
from django.utils import timezone

from ai.prompts import load_prompt, structured_block, system_instruction, untrusted_block
from ai.schemas.contracts import COVER_LETTER_SCHEMA
from ai.schemas.validate import validate as validate_schema
from apps.audit.services import observe
from apps.core.background import run_in_background
from apps.core.db import is_transient, retry_on_conflict
from apps.core.exceptions import DomainError
from apps.jobs.models import JobListing, ListingStatus
from apps.resumes import generation as resume_service
from apps.resumes.models import GenerationStatus, Resume

from . import duplicates, services, state, transitions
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

STALE_PREPARATION = timedelta(minutes=10)  # the lease; each step renews it
QUEUED, WORKER, AGENT = "queued", "worker", "agent"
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
    """A preparation whose lease ran out (the worker stopped) may be started again."""
    if application.status != state.PREPARING:
        return False
    expires = application.preparation_lease_expires_at
    if expires is None:
        started = application.preparing_started_at
        expires = started + STALE_PREPARATION if started else None
    return expires is None or expires <= timezone.now()


def new_token(holder: str) -> str:
    return f"{holder}:{uuid.uuid4().hex}"


def held_by(application: JobApplication, holder: str) -> str:
    """The application's token when ``holder`` owns the lease, otherwise empty."""
    token = application.preparation_token
    return token if token.startswith(f"{holder}:") else ""


def _lease(application: JobApplication, token: str) -> None:
    application.preparation_token = token
    application.preparation_lease_expires_at = timezone.now() + STALE_PREPARATION


_LEASE_FIELDS = ["preparation_token", "preparation_lease_expires_at", "updated_at"]


@contextmanager
def holding(application: JobApplication) -> Iterator[JobApplication | None]:
    """The locked row if this caller still holds the lease for the same listing, otherwise ``None``."""
    token = application.preparation_token
    with transaction.atomic():
        current = (
            JobApplication.objects.for_user(application.owner)
            .select_for_update(of=("self",))
            .filter(pk=application.pk, status=state.PREPARING)
            .first()
        )
        if not token or current is None or current.preparation_token != token or current.job_id != application.job_id:
            yield None
            return
        _lease(current, token)
        current.save(update_fields=_LEASE_FIELDS)
        yield current


def begin(
    user: Any,
    application_id: Any,
    *,
    source: str = services.USER_SOURCE,
    holder: str = QUEUED,
    options: dict[str, str | None] | None = None,
) -> JobApplication:
    """Claim the preparation and move to ``preparing``. An existing approval stops applying."""
    services.refresh(services.get_application(user, application_id))
    with transaction.atomic():
        application = services.get_application(user, application_id, lock=True)
        stale = is_stale(application)
        if application.status not in state.PREPARABLE and not stale:
            raise DomainError("invalid_transition", "This application cannot be prepared now.", status_code=409)
        _check_job(application)
        approval = services.active_approval(application)
        if approval is not None:
            services.close_approval(
                application, approval, ApprovalStatus.INVALIDATED, reason="Preparation was started again."
            )
        application.approved_at = None
        application.preparing_started_at = timezone.now()
        application.preparation_error = ""
        application.preparation_options = options or {}
        application.preparation_attempts = application.preparation_attempts + 1 if stale else 1
        _lease(application, new_token(holder))
        if stale:
            application.save()
            transitions.note(application, source=source, reason="Preparation restarted.")
        else:
            services.change_status(application, state.PREPARING, source=source, reason="Preparation started.")
    return application


def _enqueue(application: JobApplication) -> None:
    owner_id, app_id = str(application.owner_id), str(application.pk)
    token = application.preparation_token
    tone = application.preparation_options.get("tone")
    length = application.preparation_options.get("length")

    def run() -> None:
        from .tasks import prepare_application

        run_in_background(prepare_application.delay, owner_id, app_id, tone, length, token)

    transaction.on_commit(run)


@retry_on_conflict
def recover(application: JobApplication) -> None:
    """Restart a preparation whose lease expired, or fail it after too many attempts."""
    with transaction.atomic():
        current = services.get_application(application.owner, application.pk, lock=True)
        if not is_stale(current):
            return
        limit = settings.APPLICATION_PREPARATION_MAX_ATTEMPTS
        error = ""
        if current.preparation_attempts >= limit:
            error = f"Preparation stopped before finishing {current.preparation_attempts} times. Start it again."
        else:
            try:
                _check_job(current)
            except DomainError as exc:
                error = str(exc.detail)
        if error:
            current.preparation_error = error[:500]
            services.change_status(current, state.FAILED, source=services.SYSTEM_SOURCE, reason=error)
            if current.preparation_attempts >= limit:
                _report_repeated_failure(current, current.preparation_attempts)
            if current.job_id is None:
                observe("applications.listing_unavailable", actor=current.owner, target=current)
            return
        current.preparation_attempts += 1
        current.preparation_error = "The previous attempt stopped before finishing."
        _lease(current, new_token(QUEUED))
        current.save()
        transitions.note(
            current,
            source=services.SYSTEM_SOURCE,
            reason=f"Preparation stopped before finishing; attempt {current.preparation_attempts} of {limit}.",
        )
        _enqueue(current)


def _report_repeated_failure(application: JobApplication, times: int) -> None:
    observe("applications.preparation_failed_repeatedly", actor=application.owner, target=application, times=times)


def recover_stale(user: Any = None) -> int:
    """Used by the beat task (all users) and by the list endpoint (one user)."""
    rows = JobApplication.objects.for_user(user) if user is not None else JobApplication.objects.all()
    now = timezone.now()
    rows = rows.filter(status=state.PREPARING).filter(
        Q(preparation_lease_expires_at__lte=now) | Q(preparation_lease_expires_at__isnull=True)
    )
    found = 0
    for application in rows.select_related("owner"):
        if not is_stale(application):
            continue
        try:
            recover(application)
            found += 1
        except Exception as exc:
            logger.error(
                "Could not recover a preparation",
                extra={"application_id": str(application.pk), "error_type": type(exc).__name__},
            )
    return found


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
    error = ""
    try:
        _attach_resume(application, use_tailoring=use_tailoring, toolbox=toolbox, llm_records=llm_records)
    except DomainError as exc:
        error = str(exc.detail)[:500]
    with holding(application) as current:
        if current is None:
            return application
        current.resume_generation = application.resume_generation
        current.resume_version = application.resume_version
        current.preparation_error = application.preparation_error = error
        _sync_questions(current)
        current.prepared_at = application.prepared_at = timezone.now()
        # Never writes the status: that is the job of finish() and fail().
        current.save(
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


def _draft_letter(
    application: JobApplication,
    *,
    tone: str | None,
    length: str | None,
    regenerate: bool,
    toolbox: Any = None,
    llm_records: Any = None,
) -> dict[str, str] | None:
    """The letter to store, or ``None`` to keep the current one. Holds no lock (it may call a model)."""
    latest = services.latest_letter(application)
    explicit = regenerate or tone is not None or length is not None
    if latest is not None and not explicit and (latest.source == "user" or latest.quality_passed):
        context = letter_context(application.owner, application)
        if latest.source == "user" or not validate_letter(latest.text, context):
            return None
    tone = tone if tone in TONES else (latest.tone if latest else "professional")
    length = length if length in LENGTHS else (latest.length if latest else "standard")
    context = letter_context(application.owner, application)
    if not context.facts or not context.candidate_name:
        return None
    draft = _draft_with_llm(
        application.owner, context, tone=tone, length=length, toolbox=toolbox, llm_records=llm_records
    )
    return {
        "text": draft or template_letter(context, tone=tone, length=length),
        "tone": tone,
        "length": length,
        "source": "llm" if draft else "template",
    }


def write_cover_letter(
    application: JobApplication,
    *,
    tone: str | None = None,
    length: str | None = None,
    toolbox: Any = None,
    llm_records: Any = None,
) -> JobApplication:
    """Second step. Keeps an existing letter unless asked to change it (or the job facts changed it)."""
    letter = _draft_letter(
        application, tone=tone, length=length, regenerate=False, toolbox=toolbox, llm_records=llm_records
    )
    if letter is not None:
        with holding(application) as current:
            if current is not None:
                services.store_letter(current, **letter)
    return application


def finish(application: JobApplication, *, source: str = services.SYSTEM_SOURCE) -> JobApplication:
    """Third step: quality checks, then the approval queue when everything passes."""
    return services.revalidate(application, source=source, token=application.preparation_token)


def fail(application: JobApplication, message: str) -> None:
    with holding(application) as current:
        if current is None:
            return
        current.preparation_error = message[:500]
        services.change_status(current, state.FAILED, source=services.SYSTEM_SOURCE, reason=message)
        times = current.history.filter(new_status=state.FAILED).count()
        if times > 1:
            _report_repeated_failure(current, times)


# API entry points ----------------------------------------------------------------------------------


def request_preparation(
    user: Any, application_id: Any, *, tone: str | None = None, length: str | None = None
) -> JobApplication:
    with transaction.atomic():
        application = begin(user, application_id, options={"tone": tone, "length": length})
        _enqueue(application)
    application.refresh_from_db()
    return application


def claim(owner_id: str, application_id: str, token: str) -> JobApplication | None:
    """Swap the queued token for a worker token: a redelivered or superseded message claims nothing."""
    with transaction.atomic():
        application = (
            JobApplication.objects.select_for_update(of=("self",))
            .filter(pk=application_id, owner_id=owner_id, status=state.PREPARING)
            .first()
        )
        if application is None or not held_by(application, QUEUED) or application.preparation_token != token:
            return None
        _lease(application, new_token(WORKER))
        application.save(update_fields=_LEASE_FIELDS)
    return application


def run_preparation(owner_id: str, application_id: str, tone: str | None, length: str | None, token: str) -> None:
    application = retry_on_conflict(claim)(owner_id, application_id, token)
    if application is None:
        return
    try:
        prepare_resume_and_answers(application)
        write_cover_letter(application, tone=tone, length=length)
        finish(application)
    except DomainError as exc:
        fail(application, str(exc.detail))
    except Exception as exc:
        if isinstance(exc, IntegrityError) or (isinstance(exc, OperationalError) and is_transient(exc)):
            # Nothing was written. The lease expires and the beat task (or the next read) runs it again.
            observe("concurrency.conflict", actor=application.owner, target=application, kind=type(exc).__name__)
            return
        # The exception text is not logged: it can quote resume or answer content.
        logger.error(
            "Application preparation crashed",
            extra={"application_id": application_id, "error_type": type(exc).__name__},
        )
        fail(application, "The application could not be prepared. Try again.")


def regenerate_cover_letter(
    user: Any, application_id: Any, *, tone: str | None = None, length: str | None = None
) -> JobApplication:
    application = services.editable(user, application_id)
    before = services.latest_letter(application)
    letter = _draft_letter(application, tone=tone, length=length, regenerate=True)
    with services.editing(user, application_id) as current:
        if services.latest_letter(current) != before:
            raise DomainError("review_changed", "The cover letter changed meanwhile. Try again.", status_code=409)
        if letter is not None:
            services.store_letter(current, **letter)
    return current
