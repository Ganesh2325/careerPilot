"""JSON shapes for the Agent API (docs/api-reference.md, Agent section)."""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.db.models import Sum
from rest_framework import serializers

from ai.orchestrator.planner import STAGES

from .agents import AGENTS, agent_title
from .models import AgentExecution, AgentMessage, AgentTask, AgentWorkflow, AgentWorkflowEvent, LLMUsage, TaskStatus

_dt = serializers.DateTimeField()


def iso(value: Any) -> str | None:
    return _dt.to_representation(value) if value else None


def message_dict(msg: AgentMessage) -> dict[str, Any]:
    return {
        "id": str(msg.pk),
        "role": msg.role,
        "content": msg.content,
        "workflow_id": str(msg.workflow_id) if msg.workflow_id else None,
        "created_at": iso(msg.created_at),
    }


def _llm_info(executions: list[AgentExecution]) -> dict[str, Any] | None:
    if not executions:
        return None
    last = executions[-1]
    return {
        "provider": last.provider,
        "model": last.model,
        "is_mock": last.is_mock,
        "input_tokens": sum(e.input_tokens for e in executions),
        "output_tokens": sum(e.output_tokens for e in executions),
    }


def task_dict(task: AgentTask, executions: list[AgentExecution] | None = None) -> dict[str, Any]:
    if executions is None:
        executions = list(task.executions.all())
    duration = None
    if task.started_at and task.completed_at:
        duration = max(0, int((task.completed_at - task.started_at).total_seconds() * 1000))
    agent = AGENTS.get(task.agent_name)
    preview = agent.preview(task.output) if agent and task.status == TaskStatus.COMPLETED else None
    error = task.error
    return {
        "id": str(task.pk),
        "key": task.key,
        "agent_name": task.agent_name,
        "agent_title": agent_title(task.agent_name),
        "title": task.title,
        "stage": task.stage,
        "status": task.status,
        "depends_on": list(task.depends_on or []),
        "attempt": task.attempt,
        "max_attempts": task.max_attempts,
        "started_at": iso(task.started_at),
        "completed_at": iso(task.completed_at),
        "duration_ms": duration,
        "summary": task.summary,
        "output_preview": preview,
        "error": {"code": error.get("code"), "message": error.get("message"), "retryable": bool(error.get("retryable"))}
        if error
        else None,
        "llm": _llm_info(executions),
    }


def stage_status(statuses: list[str]) -> str:
    if not statuses:
        return "skipped"
    if any(s in (TaskStatus.RUNNING, TaskStatus.RETRY_SCHEDULED) for s in statuses):
        return "running"
    terminal = {TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.SKIPPED, TaskStatus.CANCELLED}
    if not all(s in terminal for s in statuses):
        started = any(s in terminal for s in statuses)
        return "running" if started else "pending"
    if any(s == TaskStatus.FAILED for s in statuses):
        return "failed"
    if any(s == TaskStatus.COMPLETED for s in statuses):
        return "completed"
    return "skipped"


def stages(tasks: list[AgentTask]) -> list[dict[str, Any]]:
    by_stage: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        by_stage[t.stage].append(t.status)
    return [{"key": key, "label": label, "status": stage_status(by_stage.get(key, []))} for key, label in STAGES]


def _cost(workflow: AgentWorkflow) -> dict[str, Any]:
    totals = LLMUsage.objects.filter(workflow=workflow).aggregate(
        i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("estimated_cost_usd")
    )
    cost = Decimal(totals["c"] or 0).quantize(Decimal("0.000001"))
    return {
        "input_tokens": int(totals["i"] or 0),
        "output_tokens": int(totals["o"] or 0),
        "estimated_cost_usd": str(cost),
    }


def workflow_summary(wf: AgentWorkflow, tasks: list[AgentTask] | None = None) -> dict[str, Any]:
    if tasks is None:
        tasks = list(wf.tasks.all())
    counted = [t for t in tasks if t.stage != "later_phases"]
    provider = (wf.settings_snapshot or {}).get("provider") or {}
    return {
        "id": str(wf.pk),
        "title": wf.title,
        "status": wf.status,
        "user_message": wf.user_message,
        "intent": wf.intent,
        "intent_source": wf.intent_source or None,
        "stages": stages(tasks),
        "progress": {
            "completed": sum(1 for t in counted if t.status in (TaskStatus.COMPLETED, TaskStatus.SKIPPED)),
            "total": len(counted),
        },
        "provider": {
            "name": provider.get("name", "mock"),
            "model": provider.get("model", ""),
            "is_mock": bool(provider.get("is_mock", True)),
        },
        "cost": _cost(wf),
        "created_at": iso(wf.created_at),
        "started_at": iso(wf.started_at),
        "completed_at": iso(wf.completed_at),
    }


def workflow_detail(wf: AgentWorkflow) -> dict[str, Any]:
    tasks = list(wf.tasks.all().order_by("sort_order", "created_at"))
    executions: dict[Any, list[AgentExecution]] = defaultdict(list)
    for e in AgentExecution.objects.filter(task__workflow=wf).order_by("created_at"):
        executions[e.task_id].append(e)
    error = wf.error
    return {
        **workflow_summary(wf, tasks),
        "tasks": [task_dict(t, executions.get(t.pk, [])) for t in tasks],
        "report": wf.report,
        "error": {"code": error.get("code"), "message": error.get("message")} if error else None,
        "conversation_id": str(wf.conversation_id) if wf.conversation_id else None,
    }


def event_dict(event: AgentWorkflowEvent) -> dict[str, Any]:
    return {
        "sequence": event.sequence,
        "type": event.type,
        "task_id": str(event.task_id) if event.task_id else None,
        "agent_name": event.agent_name or None,
        "payload": event.payload,
        "created_at": iso(event.created_at),
    }
