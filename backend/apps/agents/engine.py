"""Workflow executor: a state machine over AgentTask rows (docs/AGENT_ARCHITECTURE.md section 2.3).

- ``start_workflow`` writes the workflow, its planned tasks, and the first events.
- ``advance`` (under SELECT ... FOR UPDATE on the workflow row) skips tasks whose dependencies cannot
  complete, hands ready tasks to the queue up to the workflow's concurrency limit, and finishes the
  workflow when every task is terminal.
- ``execute_task`` is the worker entry point: it runs one agent, classifies failures, schedules retries
  with exponential backoff and full jitter, and calls ``advance`` again.
- ``sweep`` (Celery Beat, every minute) rescues tasks stuck in ``running`` past their time limit and
  re-queues tasks whose queue message was lost.

Lock order is always workflow row, then task rows, so two workers cannot deadlock.
With ``CELERY_TASK_ALWAYS_EAGER`` (tests, local runs without Redis) dispatched tasks go to a
thread-local queue drained by a loop, so a long workflow never recurses.
"""

from __future__ import annotations

import hashlib
import json
import logging
import random
import threading
import uuid
from collections import deque
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status as http_status

from ai.orchestrator.planner import (
    PlanSettings,
    SourceSpec,
    build_plan,
    expand_applications,
    expand_matching,
    expand_tailoring,
)
from ai.providers.base import LLMError
from ai.schemas.contracts import SearchIntent
from ai.schemas.validate import validate
from apps.audit.services import record
from apps.core.background import run_in_background
from apps.core.exceptions import DomainError
from apps.core.logging import request_id_var

from . import llm
from .agents import AGENTS, AgentContext, AgentResult
from .errors import (
    CANCELLED,
    INVALID_OUTPUT,
    AgentError,
    AgentTimeout,
    InvalidOutput,
    PermanentError,
    TransientError,
)
from .models import (
    TERMINAL_TASK,
    TERMINAL_WORKFLOW,
    AgentConversation,
    AgentMessage,
    AgentTask,
    AgentWorkflow,
    AgentWorkflowEvent,
    MessageRole,
    TaskStatus,
    WorkflowStatus,
)
from .tools import WORKFLOW_SCOPE, ToolBox

logger = logging.getLogger(__name__)

BACKOFF_BASE_S = 5.0
BACKOFF_CAP_S = 300.0
STUCK_GRACE = timedelta(seconds=30)
LOST_MESSAGE_AFTER = timedelta(minutes=10)
_local = threading.local()


# Events ----------------------------------------------------------------------------------------


def emit(workflow_id: Any, type_: str, payload: dict[str, Any], *, task: AgentTask | None = None) -> AgentWorkflowEvent:
    """Append an event with the next sequence number of the workflow."""
    with transaction.atomic():
        wf = AgentWorkflow.objects.select_for_update().only("id", "owner_id", "event_sequence").get(pk=workflow_id)
        sequence = wf.event_sequence + 1
        AgentWorkflow.objects.filter(pk=wf.pk).update(event_sequence=sequence)
        return AgentWorkflowEvent.objects.create(
            owner_id=wf.owner_id,
            workflow_id=wf.pk,
            sequence=sequence,
            type=type_,
            task=task,
            agent_name=task.agent_name if task else "",
            payload=payload,
        )


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _task_event(task: AgentTask, **extra: Any) -> None:
    from .presenters import task_dict

    emit(
        task.workflow_id,
        "task.status",
        {
            "task_id": str(task.pk),
            "key": task.key,
            "title": task.title,
            "stage": task.stage,
            "status": task.status,
            "attempt": task.attempt,
            "summary": task.summary,
            "error": task.error,
            "task": task_dict(task),  # the full Task object, so clients can update without refetching
            **extra,
        },
        task=task,
    )


# Start -----------------------------------------------------------------------------------------


def _idempotency_key(workflow_id: Any, key: str, agent_name: str, task_input: dict[str, Any], version: int) -> str:
    raw = json.dumps([str(workflow_id), key, agent_name, task_input, version], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def _create_tasks(
    workflow: AgentWorkflow, planned: list[Any], *, start_order: int, ids: dict[str, str]
) -> list[AgentTask]:
    created = []
    now = timezone.now()
    for offset, p in enumerate(planned):
        agent = AGENTS.get(p.agent_name)
        task = AgentTask(
            owner_id=workflow.owner_id,
            workflow=workflow,
            key=p.key,
            agent_name=p.agent_name,
            title=p.title,
            stage=p.stage,
            status=p.status,
            depends_on=[ids[k] for k in p.depends_on if k in ids],
            run_on_partial=p.run_on_partial,
            input=p.input,
            summary=p.summary,
            max_attempts=agent.max_attempts if agent else 0,
            timeout_s=agent.timeout_s if agent else 0,
            idempotency_key=_idempotency_key(workflow.pk, p.key, p.agent_name, p.input, workflow.profile_version),
            sort_order=start_order + offset,
            completed_at=now if p.status in (TaskStatus.COMPLETED, TaskStatus.SKIPPED) else None,
        )
        task.save()
        ids[p.key] = str(task.pk)
        created.append(task)
    return created


def workflow_settings(user: Any) -> dict[str, Any]:
    from apps.jobs import services as job_services
    from apps.jobs.sources import source_label

    from .services import get_settings

    row = get_settings(user)
    info = llm.provider_info()
    runnable, skipped = job_services.searchable_sources(user)
    if row.enabled_sources:
        runnable = [k for k in runnable if k in row.enabled_sources]
        skipped = [s for s in skipped if s["key"] in row.enabled_sources]
    return {
        "max_jobs_per_run": row.max_jobs_per_run,
        "min_match_score": row.min_match_score,
        "max_shortlist": row.max_shortlist,
        "llm_explanations_enabled": row.llm_explanations_enabled,
        "daily_token_budget": row.daily_token_budget,
        "concurrency": min(row.concurrency, settings.AGENT_MAX_CONCURRENCY),
        "max_tailored_resumes": row.max_tailored_resumes,
        "max_applications_per_workflow": row.max_applications_per_workflow,
        "enabled_agents": list(row.enabled_agents),
        "provider": {"name": info.name, "model": info.model_fast, "is_mock": info.is_mock},
        "scope": sorted(WORKFLOW_SCOPE),
        "sources": [{"key": k, "name": source_label(k)[0]} for k in runnable],
        "skipped_sources": [{**s, "name": source_label(s["key"])[0], "fetched": 0, "new": 0} for s in skipped],
    }


def start_workflow(
    user: Any,
    *,
    conversation: AgentConversation | None,
    message: str,
    intent: SearchIntent,
    intent_source: str,
    fallback_reason: str | None,
    search_profile: Any,
    llm_records: list[llm.CallRecord],
    snapshot: dict[str, Any] | None = None,
) -> AgentWorkflow:
    from apps.profiles.services import get_profile

    snapshot = snapshot or workflow_settings(user)
    sources = tuple(SourceSpec(s["key"], s["name"]) for s in snapshot["sources"])
    plan = build_plan(intent, PlanSettings(sources=sources, max_jobs_per_run=snapshot["max_jobs_per_run"]))
    now = timezone.now()
    roles = ", ".join(intent.roles[:3])
    with transaction.atomic():
        workflow = AgentWorkflow.objects.create(
            owner=user,
            conversation=conversation,
            search_profile=search_profile,
            user_message=message,
            title=(f"Job search: {roles}" if roles else "Job search")[:200],
            status=WorkflowStatus.RUNNING,
            intent=intent.to_dict(),
            intent_source=intent_source,
            plan=[asdict(p) for p in plan],
            settings_snapshot=snapshot,
            profile_version=get_profile(user).current_version,
            started_at=now,
            correlation_id=request_id_var.get() or uuid.uuid4().hex,
        )
        ids: dict[str, str] = {}
        tasks = _create_tasks(workflow, plan, start_order=0, ids=ids)
        parse = next(t for t in tasks if t.key == "parse_intent")
        parse.output = {"intent": intent.to_dict(), "intent_source": intent_source, "fallback_reason": fallback_reason}
        parse.summary = f"Interpreted the request ({'AI model' if intent_source == 'llm' else 'rules'})" + (
            f"; fallback because {fallback_reason}." if fallback_reason and intent_source == "rules" else "."
        )
        parse.started_at, parse.attempt = now, 1
        parse.save()
        llm.record(user=user, workflow=workflow, task=parse, agent_name="intent_parser", records=llm_records)
        emit(workflow.pk, "workflow.status", {"status": workflow.status, "tasks": len(tasks)})
        for task in tasks:
            if task.status != TaskStatus.PENDING:
                _task_event(task)
        record("agents.workflow_started", actor=user, target=workflow, intent_source=intent_source)
        transaction.on_commit(lambda: advance(workflow.pk))
    return workflow


# Advance ---------------------------------------------------------------------------------------


def _skip(task: AgentTask, reason: str) -> None:
    task.status = TaskStatus.SKIPPED
    task.summary = reason[:500]
    task.completed_at = timezone.now()
    task.save(update_fields=["status", "summary", "completed_at", "updated_at"])
    _task_event(task)


def advance(workflow_id: Any) -> list[str]:
    """Dispatch every task that can run now. Safe to call any number of times, from any worker."""
    to_dispatch: list[str] = []
    with transaction.atomic():
        wf = AgentWorkflow.objects.select_for_update().filter(pk=workflow_id).first()
        if wf is None or wf.status in TERMINAL_WORKFLOW:
            return []
        tasks = list(AgentTask.objects.select_for_update().filter(workflow=wf).order_by("sort_order"))
        by_id = {str(t.pk): t for t in tasks}
        now = timezone.now()
        if wf.cancel_requested:
            for t in tasks:
                if t.status in (TaskStatus.PENDING, TaskStatus.RETRY_SCHEDULED):
                    t.status, t.completed_at, t.queued_at = TaskStatus.CANCELLED, now, None
                    t.summary = "Cancelled before it ran."
                    t.save(update_fields=["status", "completed_at", "queued_at", "summary", "updated_at"])
                    _task_event(t)
            if not any(t.status == TaskStatus.RUNNING for t in tasks):
                _finalize(wf, tasks, WorkflowStatus.CANCELLED)
            return []

        changed = True
        while changed:
            changed = False
            for t in tasks:
                if t.status != TaskStatus.PENDING or t.queued_at is not None:
                    continue
                deps = [by_id[d] for d in t.depends_on if d in by_id]
                if all(d.status == TaskStatus.COMPLETED for d in deps):
                    continue
                if all(d.status in TERMINAL_TASK for d in deps):
                    if t.run_on_partial and any(d.status == TaskStatus.COMPLETED for d in deps):
                        continue
                    blocker = next(d for d in deps if d.status != TaskStatus.COMPLETED)
                    _skip(t, f"Skipped because '{blocker.title}' did not complete.")
                    changed = True

        def ready(t: AgentTask) -> bool:
            if t.status != TaskStatus.PENDING or t.queued_at is not None:
                return False
            deps = [by_id[d] for d in t.depends_on if d in by_id]
            return all(d.status == TaskStatus.COMPLETED for d in deps) or (
                t.run_on_partial
                and all(d.status in TERMINAL_TASK for d in deps)
                and any(d.status == TaskStatus.COMPLETED for d in deps)
            )

        in_flight = sum(
            1
            for t in tasks
            if t.status in (TaskStatus.RUNNING, TaskStatus.RETRY_SCHEDULED)
            or (t.status == TaskStatus.PENDING and t.queued_at is not None)
        )
        limit = max(1, int((wf.settings_snapshot or {}).get("concurrency") or 1))
        for t in [t for t in tasks if ready(t)][: max(0, limit - in_flight)]:
            t.queued_at = now
            t.save(update_fields=["queued_at", "updated_at"])
            to_dispatch.append(str(t.pk))
        if all(t.status in TERMINAL_TASK for t in tasks):
            _finalize(wf, tasks, None)
        if to_dispatch:
            transaction.on_commit(lambda: dispatch(to_dispatch))
    return to_dispatch


def _drain(task_ids: list[str]) -> None:
    """Eager mode: run tasks, and the tasks they unlock, one after another in this thread."""
    queue: deque[str] | None = getattr(_local, "queue", None)
    if queue is not None:  # already draining on this thread
        queue.extend(task_ids)
        return
    _local.queue = deque(task_ids)
    try:
        while _local.queue:
            execute_task(_local.queue.popleft())
    finally:
        _local.queue = None


def dispatch(task_ids: list[str], countdown: float | None = None) -> None:
    if not task_ids:
        return
    if settings.CELERY_TASK_ALWAYS_EAGER:
        queue: deque[str] | None = getattr(_local, "queue", None)
        if queue is not None:  # already inside the drain loop below
            queue.extend(task_ids)
            return
        run_in_background(_drain, list(task_ids))
        return
    from .tasks import run_agent_task

    for task_id in task_ids:
        run_agent_task.apply_async(args=[task_id], countdown=countdown)


def _completion_message(wf: AgentWorkflow, tasks: list[AgentTask], status: str) -> str:
    report = wf.report or {}
    if status == WorkflowStatus.CANCELLED:
        done = sum(1 for t in tasks if t.status == TaskStatus.COMPLETED)
        return f"The search was cancelled. {done} completed step(s) and their results were kept."
    if not report:
        failed = next((t for t in tasks if t.status == TaskStatus.FAILED), None)
        reason = f" '{failed.title}' failed: {(failed.error or {}).get('message', '')}" if failed else ""
        return (f"The search could not finish.{reason} You can retry the failed step.")[:8000]
    stats = report.get("stats") or {}
    text = (
        f"{report.get('headline', 'Search finished')}. Evaluated {stats.get('evaluated', 0)} job(s) and "
        f"shortlisted {stats.get('shortlisted', 0)}."
    )
    documents = report.get("documents") or []
    if documents:
        text += f" Prepared {len(documents)} tailored resume draft(s) for your review; nothing was submitted."
    applications = report.get("applications") or []
    if applications:
        waiting = sum(1 for a in applications if a.get("readiness") == "ready_for_review")
        text += (
            f" Created {len(applications)} application draft(s), {waiting} ready for your approval; "
            "nothing was submitted."
        )
    if status == WorkflowStatus.COMPLETED_WITH_ERRORS:
        text += " Some steps failed; the report lists them."
    if not (report.get("qa") or {}).get("passed", True):
        text += " Some quality checks failed; see the report."
    return text[:8000]


def _finalize(wf: AgentWorkflow, tasks: list[AgentTask], status: str | None) -> None:
    now = timezone.now()
    if status is None:
        report_task = next((t for t in tasks if t.key == "compile_report"), None)
        failed = [t for t in tasks if t.status == TaskStatus.FAILED]
        if report_task is not None and report_task.status == TaskStatus.COMPLETED:
            status = WorkflowStatus.COMPLETED_WITH_ERRORS if failed else WorkflowStatus.COMPLETED
        else:
            status = WorkflowStatus.FAILED
            first = failed[0] if failed else None
            wf.error = {
                "code": (first.error or {}).get("code", "workflow_failed") if first else "workflow_failed",
                "message": f"'{first.title}' failed: {(first.error or {}).get('message', '')}"[:500]
                if first
                else "The workflow could not produce a report.",
            }
            searches = [t for t in tasks if t.key.startswith("discover:")]
            if searches and all(t.status == TaskStatus.FAILED for t in searches):
                wf.error = {
                    "code": "no_source_reachable",
                    "message": (
                        "No job source could be reached. Check your internet connection and try again in a minute. "
                        "To test the sources, run: python manage.py check_sources"
                    ),
                }
    wf.status, wf.completed_at = status, now
    wf.save(update_fields=["status", "completed_at", "error", "updated_at"])
    emit(wf.pk, "workflow.status", {"status": status, "completed_at": _iso(now)})
    if wf.conversation_id:
        content = _completion_message(wf, tasks, status)
        msg = AgentMessage.objects.create(
            owner_id=wf.owner_id,
            conversation_id=wf.conversation_id,
            role=MessageRole.ASSISTANT,
            content=content,
            workflow=wf,
        )
        AgentConversation.objects.filter(pk=wf.conversation_id).update(last_message_at=now)
        emit(
            wf.pk,
            "message",
            {
                "message_id": str(msg.pk),
                "role": msg.role,
                "content": content,
                "conversation_id": str(wf.conversation_id),
            },
        )
    record(f"agents.workflow_{status}", actor=wf.owner, target=wf)


# Execute ---------------------------------------------------------------------------------------


def _backoff(attempt: int) -> float:
    """Full jitter: uniform(0, min(cap, base * 2^(attempt-1)))."""
    return random.uniform(0, min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** max(0, attempt - 1))))  # noqa: S311


def _classify(exc: BaseException) -> AgentError:
    if isinstance(exc, AgentError):
        return exc
    if isinstance(exc, LLMError):
        return (TransientError if exc.retryable else PermanentError)(exc.message, code=exc.code)
    try:
        from celery.exceptions import SoftTimeLimitExceeded
    except ImportError:  # pragma: no cover
        SoftTimeLimitExceeded = ()  # type: ignore[assignment,misc]
    if isinstance(exc, SoftTimeLimitExceeded):
        return AgentTimeout("This step took longer than its time limit.")
    return PermanentError("The step failed unexpectedly.", code="internal_error")


def _after_complete(wf: AgentWorkflow, task: AgentTask) -> None:
    if task.key == "prefilter":
        _expand_matching(wf, task)
    elif task.key == "resume_selection":
        _expand_tailoring(wf, task)
    elif task.key == "application_selection":
        _expand_applications(wf, task)
    elif task.key == "compile_report":
        wf.report = (task.output or {}).get("report")
        wf.save(update_fields=["report", "updated_at"])
        stats = (wf.report or {}).get("stats") or {}
        emit(wf.pk, "workflow.report", {"headline": (wf.report or {}).get("headline"), "stats": stats})


def _expand_matching(wf: AgentWorkflow, prefilter: AgentTask) -> None:
    AgentTask.objects.filter(workflow=wf, key__startswith="match:batch-").exclude(status=TaskStatus.RUNNING).delete()
    enabled = (wf.settings_snapshot or {}).get("enabled_agents") or ["job_matching"]
    job_ids = list((prefilter.output or {}).get("kept") or []) if "job_matching" in enabled else []
    planned = expand_matching(job_ids)
    ids = {"prefilter": str(prefilter.pk)}
    qa = AgentTask.objects.get(workflow=wf, key="qa_review")
    created = _create_tasks(wf, planned, start_order=prefilter.sort_order + 1, ids=ids) if planned else []
    # Keep the display order: batches right after the prefilter, everything after them shifted.
    shift = len(created)
    if shift:
        AgentTask.objects.filter(workflow=wf, sort_order__gt=prefilter.sort_order).exclude(
            pk__in=[t.pk for t in created]
        ).update(sort_order=F("sort_order") + shift)
    batch_ids = [str(t.pk) for t in created]
    selection = AgentTask.objects.filter(workflow=wf, key="resume_selection").first()
    if selection is not None:  # resume selection needs every batch's scores
        selection.depends_on = [str(prefilter.pk), *batch_ids]
        selection.save(update_fields=["depends_on", "updated_at"])
    tailoring = [
        str(pk)
        for pk in AgentTask.objects.filter(workflow=wf, key__startswith="tailor_resume:").values_list("pk", flat=True)
    ]
    queue = [str(pk) for pk in AgentTask.objects.filter(workflow=wf, key="approval_queue").values_list("pk", flat=True)]
    qa.depends_on = [
        str(prefilter.pk),
        *batch_ids,
        *queue,
        *([str(selection.pk)] if selection is not None else []),
        *tailoring,
    ]
    qa.save(update_fields=["depends_on", "updated_at"])
    wf.plan = [p for p in (wf.plan or []) if not str(p.get("key", "")).startswith("match:batch-")] + [
        asdict(p) for p in planned
    ]
    wf.save(update_fields=["plan", "updated_at"])
    for t in created:
        _task_event(t)


def _expand_tailoring(wf: AgentWorkflow, selection: AgentTask) -> None:
    """One tailoring task per selected job; QA waits for them (run_on_partial, so one failure is reported)."""
    AgentTask.objects.filter(workflow=wf, key__startswith="tailor_resume:").exclude(status=TaskStatus.RUNNING).delete()
    planned = expand_tailoring(list((selection.output or {}).get("selected") or []))
    ids = {"resume_selection": str(selection.pk)}
    created = _create_tasks(wf, planned, start_order=selection.sort_order + 1, ids=ids) if planned else []
    if created:
        AgentTask.objects.filter(workflow=wf, sort_order__gt=selection.sort_order).exclude(
            pk__in=[t.pk for t in created]
        ).update(sort_order=F("sort_order") + len(created))
    qa = AgentTask.objects.get(workflow=wf, key="qa_review")
    existing = {str(pk) for pk in AgentTask.objects.filter(workflow=wf).values_list("pk", flat=True)}
    qa.depends_on = list(dict.fromkeys([*(d for d in qa.depends_on if d in existing), *(str(t.pk) for t in created)]))
    qa.save(update_fields=["depends_on", "updated_at"])
    applications = AgentTask.objects.filter(workflow=wf, key="application_selection").first()
    if applications is not None:  # applications reuse the drafts, so wait for tailoring to finish
        applications.depends_on = [str(selection.pk), *(str(t.pk) for t in created)]
        applications.save(update_fields=["depends_on", "updated_at"])
    wf.plan = [p for p in (wf.plan or []) if not str(p.get("key", "")).startswith("tailor_resume:")] + [
        asdict(p) for p in planned
    ]
    wf.save(update_fields=["plan", "updated_at"])
    for t in created:
        _task_event(t)


_APPLICATION_PREFIXES = ("prepare_application:", "cover_letter:", "application_quality:")


def _expand_applications(wf: AgentWorkflow, selection: AgentTask) -> None:
    """One chain per selected job; the approval queue and QA wait for the checks."""
    existing_tasks = AgentTask.objects.filter(workflow=wf)
    for task in existing_tasks:
        if task.key.startswith(_APPLICATION_PREFIXES) and task.status != TaskStatus.RUNNING:
            task.delete()
    planned = expand_applications(list((selection.output or {}).get("selected") or []))
    ids = {"application_selection": str(selection.pk)}
    created = _create_tasks(wf, planned, start_order=selection.sort_order + 1, ids=ids) if planned else []
    if created:
        AgentTask.objects.filter(workflow=wf, sort_order__gt=selection.sort_order).exclude(
            pk__in=[t.pk for t in created]
        ).update(sort_order=F("sort_order") + len(created))
    queue = AgentTask.objects.get(workflow=wf, key="approval_queue")
    checks = [str(t.pk) for t in created if t.key.startswith("application_quality:")]
    queue.depends_on = [str(selection.pk), *checks]
    queue.save(update_fields=["depends_on", "updated_at"])
    wf.plan = [p for p in (wf.plan or []) if not str(p.get("key", "")).startswith(_APPLICATION_PREFIXES)] + [
        asdict(p) for p in planned
    ]
    wf.save(update_fields=["plan", "updated_at"])
    for t in created:
        _task_event(t)


def _save_outcome(task: AgentTask, wf: AgentWorkflow, result: AgentResult | None, error: AgentError | None) -> None:
    now = timezone.now()
    if error is None and result is not None:
        task.status, task.output, task.error = TaskStatus.COMPLETED, result.output, None
        task.summary, task.completed_at = result.summary[:500], now
        task.save()
        _task_event(task)
        _after_complete(wf, task)
        return
    assert error is not None  # noqa: S101
    if error.kind == CANCELLED:
        task.status, task.completed_at = TaskStatus.CANCELLED, now
        task.summary = "Stopped because the workflow was cancelled."
        task.save()
        _task_event(task)
        return
    limit = min(task.max_attempts, 2) if error.kind == INVALID_OUTPUT else task.max_attempts
    task.error = {"code": error.code, "message": error.message[:500], "retryable": error.retryable}
    if error.retryable and task.attempt < limit:
        delay = _backoff(task.attempt)
        task.status, task.queued_at = TaskStatus.RETRY_SCHEDULED, now
        task.next_retry_at = now + timedelta(seconds=delay)
        task.summary = f"Attempt {task.attempt} failed ({error.code}); retrying."
        task.save()
        _task_event(task, next_retry_at=_iso(task.next_retry_at))
        task_id = str(task.pk)
        transaction.on_commit(lambda: dispatch([task_id], countdown=delay))
        return
    task.status, task.completed_at = TaskStatus.FAILED, now
    task.summary = error.message[:500]
    task.save()
    _task_event(task)


def execute_task(task_id: Any) -> None:
    """Run one task. Idempotent: a task that is not waiting to run (duplicate delivery) is left alone."""
    with transaction.atomic():
        row = AgentTask.objects.filter(pk=task_id).only("workflow_id").first()
        if row is None:
            return
        wf = AgentWorkflow.objects.select_for_update(of=("self",)).select_related("owner").get(pk=row.workflow_id)
        task = AgentTask.objects.select_for_update().get(pk=task_id)
        if task.status not in (TaskStatus.PENDING, TaskStatus.RETRY_SCHEDULED):
            return
        if task.status == TaskStatus.PENDING and task.queued_at is None:
            return
        if wf.status in TERMINAL_WORKFLOW or wf.cancel_requested:
            task.status, task.completed_at, task.queued_at = TaskStatus.CANCELLED, timezone.now(), None
            task.summary = "Cancelled before it ran."
            task.save()
            _task_event(task)
            cancelled = True
        else:
            cancelled = False
            task.status, task.attempt = TaskStatus.RUNNING, task.attempt + 1
            task.started_at, task.queued_at, task.next_retry_at = timezone.now(), None, None
            task.save()
            _task_event(task)
    if cancelled:
        advance(wf.pk)
        return

    agent = AGENTS.get(task.agent_name)
    result: AgentResult | None = None
    error: AgentError | None = None
    records: list[llm.CallRecord] = []
    if agent is None:
        error = PermanentError("No agent implements this step.", code="unknown_agent")
    else:
        scope = set((wf.settings_snapshot or {}).get("scope") or WORKFLOW_SCOPE)
        tools = ToolBox(user=wf.owner, workflow=wf, granted=agent.permissions & scope)

        def load_outputs() -> dict[str, dict[str, Any]]:
            done = AgentTask.objects.filter(workflow_id=wf.pk, status=TaskStatus.COMPLETED)
            return {t.key: t.output or {} for t in done}

        ctx = AgentContext(
            user=wf.owner,
            workflow=wf,
            task=task,
            tools=tools,
            timeout_s=float(task.timeout_s or agent.timeout_s),
            emit=lambda type_, payload: emit(wf.pk, type_, {"task_id": str(task.pk), **payload}, task=task),
            is_cancel_requested=lambda: AgentWorkflow.objects.filter(pk=wf.pk, cancel_requested=True).exists(),
            load_outputs=load_outputs,
        )
        try:
            result = agent.run(ctx)
            problems = validate(result.output, agent.output_schema)
            if problems:
                raise InvalidOutput("The step produced output in an unexpected shape.", code="invalid_output")
        except BaseException as exc:
            if isinstance(exc, KeyboardInterrupt | SystemExit):
                raise
            error = _classify(exc)
            if error.code == "internal_error":
                logger.exception("Agent task crashed", extra={"task_id": str(task.pk), "agent": task.agent_name})
            result = None
        records = ctx.llm_records

    with transaction.atomic():
        wf = AgentWorkflow.objects.select_for_update(of=("self",)).select_related("owner").get(pk=wf.pk)
        task = AgentTask.objects.select_for_update().get(pk=task.pk)
        llm.record(user=wf.owner, workflow=wf, task=task, agent_name=task.agent_name, records=records)
        if task.status == TaskStatus.RUNNING:  # the sweeper may have taken it over
            _save_outcome(task, wf, result, error)
    advance(wf.pk)


# Cancel, retry, sweep --------------------------------------------------------------------------


def _owned_workflow(user: Any, workflow_id: Any) -> AgentWorkflow:
    wf = AgentWorkflow.objects.for_user(user).filter(pk=workflow_id).first()
    if wf is None:
        raise DomainError("not_found", "Workflow not found.", status_code=http_status.HTTP_404_NOT_FOUND)
    return wf


def cancel_workflow(user: Any, workflow_id: Any) -> AgentWorkflow:
    wf = _owned_workflow(user, workflow_id)
    with transaction.atomic():
        wf = AgentWorkflow.objects.select_for_update().get(pk=wf.pk)
        if wf.status in TERMINAL_WORKFLOW or wf.cancel_requested:
            return wf
        wf.cancel_requested = True
        wf.save(update_fields=["cancel_requested", "updated_at"])
        emit(wf.pk, "workflow.status", {"status": wf.status, "cancel_requested": True})
        record("agents.workflow_cancel_requested", actor=user, target=wf)
    advance(wf.pk)
    wf.refresh_from_db()
    return wf


def _reset(task: AgentTask) -> None:
    task.status, task.attempt, task.error, task.output, task.summary = TaskStatus.PENDING, 0, None, None, ""
    task.queued_at = task.next_retry_at = task.started_at = task.completed_at = None
    task.save()
    _task_event(task)


def retry_task(user: Any, task_id: Any) -> AgentWorkflow:
    task = AgentTask.objects.for_user(user).filter(pk=task_id).first()
    if task is None:
        raise DomainError("not_found", "Task not found.", status_code=http_status.HTTP_404_NOT_FOUND)
    with transaction.atomic():
        wf = AgentWorkflow.objects.select_for_update().get(pk=task.workflow_id)
        tasks = list(AgentTask.objects.select_for_update().filter(workflow=wf))
        task = next(t for t in tasks if t.pk == task.pk)
        if task.status != TaskStatus.FAILED:
            raise DomainError("task_not_failed", "Only a failed step can be retried.", status_code=409)
        if wf.status == WorkflowStatus.CANCELLED or wf.cancel_requested:
            raise DomainError("workflow_cancelled", "This workflow was cancelled.", status_code=409)
        # Reset the task and everything downstream of it (skipped steps and summaries built without it).
        downstream = {str(task.pk)}
        changed = True
        while changed:
            changed = False
            for t in tasks:
                if str(t.pk) not in downstream and set(t.depends_on) & downstream:
                    downstream.add(str(t.pk))
                    changed = True
        for t in tasks:
            if str(t.pk) in downstream and t.agent_name in AGENTS and t.status != TaskStatus.RUNNING:
                _reset(t)
                if t.key == "compile_report":
                    wf.report = None
        wf.status, wf.completed_at, wf.error = WorkflowStatus.RUNNING, None, None
        wf.save(update_fields=["status", "completed_at", "error", "report", "updated_at"])
        emit(wf.pk, "workflow.status", {"status": wf.status, "retried_task_id": str(task.pk)})
        record("agents.task_retried", actor=user, target=task, agent=task.agent_name)
    advance(wf.pk)
    wf.refresh_from_db()
    return wf


def sweep(now: datetime | None = None) -> int:
    """Rescue tasks stuck in running past their time limit, and re-queue lost queue messages."""
    now = now or timezone.now()
    rescued = 0
    for task in AgentTask.objects.filter(status=TaskStatus.RUNNING, started_at__lt=now - STUCK_GRACE):
        if task.started_at and task.started_at + timedelta(seconds=task.timeout_s) + STUCK_GRACE > now:
            continue
        with transaction.atomic():
            wf = AgentWorkflow.objects.select_for_update().get(pk=task.workflow_id)
            locked = AgentTask.objects.select_for_update().get(pk=task.pk)
            if locked.status != TaskStatus.RUNNING:
                continue
            _save_outcome(locked, wf, None, AgentTimeout("The worker running this step stopped responding."))
        advance(task.workflow_id)
        rescued += 1
    lost = AgentTask.objects.filter(
        status=TaskStatus.PENDING, queued_at__lt=now - LOST_MESSAGE_AFTER
    ) | AgentTask.objects.filter(status=TaskStatus.RETRY_SCHEDULED, next_retry_at__lt=now - LOST_MESSAGE_AFTER)
    for task in lost:
        AgentTask.objects.filter(pk=task.pk, status=task.status).update(queued_at=now, next_retry_at=None)
        dispatch([str(task.pk)])
        rescued += 1
    return rescued
