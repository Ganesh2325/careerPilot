"""Agent services: chat entry point, settings, usage, activity. Every function is owner-scoped."""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from rest_framework import status as http_status

from ai.orchestrator.planner import LATER_OUTCOMES
from ai.schemas.contracts import SearchIntent
from apps.audit.services import record
from apps.core.exceptions import DomainError
from apps.preferences.models import CareerSearchProfile

from . import engine, llm
from .agents import AGENTS
from .agents.applications import application_limit
from .agents.intake import IntentParserAgent
from .agents.tailoring import tailoring_limit
from .constants import AVAILABLE_AGENTS, MANDATORY_AGENTS
from .models import (
    TERMINAL_WORKFLOW,
    AgentConversation,
    AgentMessage,
    AgentSettings,
    AgentTask,
    AgentWorkflow,
    LLMUsage,
    MessageRole,
    TaskStatus,
)
from .presenters import iso, message_dict, task_dict, workflow_summary
from .tools import WORKFLOW_SCOPE, ToolBox


def _not_found(what: str) -> DomainError:
    return DomainError("not_found", f"{what} not found.", status_code=http_status.HTTP_404_NOT_FOUND)


# Settings --------------------------------------------------------------------------------------


def get_settings(user: Any) -> AgentSettings:
    row, _ = AgentSettings.objects.get_or_create(owner=user)
    return row


def settings_dict(row: AgentSettings) -> dict[str, Any]:
    return {
        "enabled_agents": list(row.enabled_agents),
        "enabled_sources": list(row.enabled_sources),
        "max_jobs_per_run": row.max_jobs_per_run,
        "min_match_score": row.min_match_score,
        "max_shortlist": row.max_shortlist,
        "llm_explanations_enabled": row.llm_explanations_enabled,
        "daily_token_budget": row.daily_token_budget,
        "concurrency": row.concurrency,
        "max_tailored_resumes": row.max_tailored_resumes,
        "max_applications_per_workflow": row.max_applications_per_workflow,
    }


def update_settings(user: Any, data: dict[str, Any]) -> AgentSettings:
    from apps.jobs import sources

    if "enabled_agents" in data:
        unknown = sorted(set(data["enabled_agents"]) - set(AVAILABLE_AGENTS))
        if unknown:
            raise DomainError("agent_not_available", "Some agents are not available.", details={"agents": unknown})
        missing = sorted(MANDATORY_AGENTS - set(data["enabled_agents"]))
        if missing:
            raise DomainError(
                "agent_required", "These agents always run and cannot be turned off.", details={"agents": missing}
            )
        data["enabled_agents"] = [a for a in AVAILABLE_AGENTS if a in data["enabled_agents"]]
    if "enabled_sources" in data:
        known = {e.metadata.key for e in sources.get_registry().catalog() if e.metadata.supports_search}
        unknown = sorted(set(data["enabled_sources"]) - known)
        if unknown:
            raise DomainError("unknown_source", "Some sources are not known.", details={"sources": unknown})
        data["enabled_sources"] = list(dict.fromkeys(data["enabled_sources"]))
    row = get_settings(user)
    for key, value in data.items():
        setattr(row, key, value)
    row.save()
    record("agents.settings_updated", actor=user, target=row, fields=sorted(data))
    return row


# Chat ------------------------------------------------------------------------------------------


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def interpretation_text(
    intent: SearchIntent,
    *,
    profile: CareerSearchProfile | None,
    sources: int,
    tailor_limit: int = 0,
    apply_limit: int = 0,
) -> str:
    roles = intent.roles or list(profile.target_titles if profile else [])
    parts = [f"{_join(roles[:5])} roles" if roles else "jobs"]
    if not intent.roles and profile is not None:
        parts[0] += f" (from your search profile '{profile.name}')"
    locations = intent.locations or list(profile.locations if profile else [])
    if locations:
        parts.append(f"in {_join(locations[:6])}")
    if intent.experience_levels or intent.max_years_experience is not None:
        labels = {"fresher": "fresher", "early_career": "early career", "mid_level": "mid level", "senior": "senior"}
        exp = _join([labels[e] for e in intent.experience_levels])
        if intent.max_years_experience is not None:
            exp = (
                f"{exp} (up to {intent.max_years_experience} years)"
                if exp
                else f"up to {intent.max_years_experience} years"
            )
        parts.append(f"for {exp} candidates")
    if intent.work_modes:
        parts.append(f"preferring {' or '.join(intent.work_modes)} work")
    if intent.freshness_days:
        parts.append(f"posted in the last {intent.freshness_days} days")
    head = parts[0] + (f" {parts[1]}" if len(parts) > 1 and parts[1].startswith("in ") else "")
    rest = parts[2:] if head != parts[0] else parts[1:]
    text = "I understood your request: " + ", ".join([head, *rest]) + "."
    if intent.target_count:
        text += f" You asked for {intent.target_count} opportunities."
    skills = [*intent.required_skills, *intent.preferred_skills]
    if skills:
        text += f" Technologies to favor: {_join(skills[:10])}."
    if intent.notes:
        text += " Notes: " + "; ".join(intent.notes[:5]) + "."
    if intent.company_exclude:
        text += f" Excluding {_join(intent.company_exclude[:5])}."
    text += (
        f" I will search {sources} source{'s' if sources != 1 else ''}, remove duplicates, evaluate matches against "
        "your verified profile, and run quality checks."
    )
    if "tailor_resumes" in intent.outcomes:
        if tailor_limit > 0:
            text += (
                f" I will also tailor your resume for up to {tailor_limit} of the best matches, using only your "
                "verified facts; you review every change before saving."
            )
        else:
            text += " Resume tailoring is turned off in your agent settings, so no resume will be tailored."
    if "prepare_applications" in intent.outcomes:
        if apply_limit > 0:
            text += (
                f" I will prepare applications with a cover letter for up to {apply_limit} of the best matches and "
                "put them in your approval queue. Nothing will be submitted."
            )
        else:
            text += " Application preparation is turned off in your agent settings."
    later = [o for o in intent.outcomes if o in LATER_OUTCOMES]
    if later:
        text += (
            " Not available yet: "
            + "; ".join(LATER_OUTCOMES[o][1].lower() for o in later)
            + ". Nothing will be submitted or sent."
        )
    if intent.skip_applied:
        text += " Jobs you already applied to will be left out."
    if sources == 0:
        text += " No job source can run right now; add a company job board or enable a source to get results."
    return text[:8000]


CLARIFICATION = (
    'Which roles should I search for? For example: "Find Backend Developer jobs in Pune posted this week." '
    "You can also save target roles in your search preferences, and I will use them when a request names none."
)


def chat(
    user: Any, *, message: str, conversation_id: Any = None, search_profile_id: Any = None
) -> tuple[dict[str, Any], int]:
    conversation = None
    if conversation_id is not None:
        conversation = AgentConversation.objects.for_user(user).filter(pk=conversation_id).first()
        if conversation is None:
            raise _not_found("Conversation")
    profiles = CareerSearchProfile.objects.for_user(user)
    profile = None
    if search_profile_id is not None:
        profile = profiles.filter(pk=search_profile_id).first()
        if profile is None:
            raise _not_found("Search profile")
    else:
        profile = profiles.filter(is_active=True).order_by("-is_default", "name").first()

    tools = ToolBox(user=user, workflow=None, granted=IntentParserAgent.permissions & WORKFLOW_SCOPE)
    intent, source, records, fallback = IntentParserAgent().interpret(tools, message)
    needs_clarification = not intent.roles and not (profile and profile.target_titles)
    snapshot = None if needs_clarification else engine.workflow_settings(user)

    now = timezone.now()
    with transaction.atomic():
        if conversation is None:
            conversation = AgentConversation.objects.create(
                owner=user, title=" ".join(message.split())[:80], last_message_at=now
            )
        user_msg = AgentMessage.objects.create(
            owner=user, conversation=conversation, role=MessageRole.USER, content=message
        )
        if needs_clarification:
            llm.record(user=user, workflow=None, task=None, agent_name="intent_parser", records=records)
            reply = AgentMessage.objects.create(
                owner=user, conversation=conversation, role=MessageRole.ASSISTANT, content=CLARIFICATION
            )
            workflow = None
        else:
            assert snapshot is not None  # noqa: S101
            workflow = engine.start_workflow(
                user,
                conversation=conversation,
                message=message,
                intent=intent,
                intent_source=source,
                fallback_reason=fallback,
                search_profile=profile,
                llm_records=records,
                snapshot=snapshot,
            )
            reply = AgentMessage.objects.create(
                owner=user,
                conversation=conversation,
                role=MessageRole.ASSISTANT,
                content=interpretation_text(
                    intent,
                    profile=profile,
                    sources=len(snapshot["sources"]),
                    tailor_limit=tailoring_limit(snapshot),
                    apply_limit=application_limit(snapshot),
                ),
                workflow=workflow,
            )
            user_msg.workflow = workflow
            user_msg.save(update_fields=["workflow", "updated_at"])
        conversation.last_message_at = timezone.now()
        conversation.save(update_fields=["last_message_at", "updated_at"])
    # In eager mode the workflow has already run by now (on_commit); report its current state.
    body = {
        "conversation_id": str(conversation.pk),
        "user_message": message_dict(user_msg),
        "assistant_message": message_dict(reply),
        "workflow": workflow_summary(AgentWorkflow.objects.get(pk=workflow.pk)) if workflow else None,
    }
    return body, (http_status.HTTP_202_ACCEPTED if workflow else http_status.HTTP_200_OK)


# Reads -----------------------------------------------------------------------------------------


def get_workflow(user: Any, workflow_id: Any) -> AgentWorkflow:
    wf = AgentWorkflow.objects.for_user(user).filter(pk=workflow_id).first()
    if wf is None:
        raise _not_found("Workflow")
    return wf


def get_conversation(user: Any, conversation_id: Any) -> AgentConversation:
    conv = AgentConversation.objects.for_user(user).filter(pk=conversation_id).first()
    if conv is None:
        raise _not_found("Conversation")
    return conv


def usage(user: Any, days: int) -> dict[str, Any]:
    since = timezone.now() - timedelta(days=days)
    rows = LLMUsage.objects.for_user(user).filter(created_at__gte=since)
    totals = rows.aggregate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("estimated_cost_usd"))

    def money(value: Any) -> str:
        return str(Decimal(value or 0).quantize(Decimal("0.000001")))

    by_agent = [
        {
            "agent_name": r["agent_name"],
            "calls": r["calls"],
            "input_tokens": int(r["i"] or 0),
            "output_tokens": int(r["o"] or 0),
            "estimated_cost_usd": money(r["c"]),
        }
        for r in rows.values("agent_name")
        .order_by("agent_name")
        .annotate(calls=Count("id"), i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("estimated_cost_usd"))
    ]
    by_day = [
        {
            "date": r["day"].isoformat(),
            "input_tokens": int(r["i"] or 0),
            "output_tokens": int(r["o"] or 0),
            "estimated_cost_usd": money(r["c"]),
        }
        for r in rows.annotate(day=TruncDate("created_at"))
        .values("day")
        .order_by("day")
        .annotate(i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("estimated_cost_usd"))
    ]
    info = llm.provider_info()
    return {
        "provider": {
            "name": info.name,
            "model_fast": info.model_fast,
            "model_standard": info.model_standard,
            "is_mock": info.is_mock,
            "configured": info.configured,
        },
        "totals": {
            "input_tokens": int(totals["i"] or 0),
            "output_tokens": int(totals["o"] or 0),
            "estimated_cost_usd": money(totals["c"]),
        },
        "by_agent": by_agent,
        "by_day": by_day,
        "today_tokens": llm.tokens_used_today(user),
        "daily_token_budget": get_settings(user).daily_token_budget,
    }


def activity(user: Any) -> dict[str, Any]:
    tasks = AgentTask.objects.for_user(user)
    active = AgentWorkflow.objects.for_user(user).exclude(status__in=TERMINAL_WORKFLOW)
    week = timezone.now() - timedelta(days=7)
    finished = defaultdict(lambda: {"completed": 0, "failed": 0})
    for row in (
        tasks.filter(completed_at__gte=week, status__in=[TaskStatus.COMPLETED, TaskStatus.FAILED])
        .values("agent_name", "status")
        .annotate(n=Count("id"))
    ):
        finished[row["agent_name"]][row["status"]] = row["n"]
    agents = []
    for name, agent in AGENTS.items():
        mine = tasks.filter(agent_name=name)
        running = mine.filter(status=TaskStatus.RUNNING, workflow__in=active).order_by("-started_at").first()
        waiting = (
            mine.filter(status__in=[TaskStatus.PENDING, TaskStatus.RETRY_SCHEDULED], workflow__in=active)
            .order_by("sort_order")
            .first()
        )
        last_done = mine.filter(status=TaskStatus.COMPLETED).order_by("-completed_at").first()
        last_end = mine.filter(status__in=[TaskStatus.COMPLETED, TaskStatus.FAILED]).order_by("-completed_at").first()
        if running:
            state, current = "running", running
        elif waiting:
            state, current = "waiting", waiting
        elif last_end is not None and last_end.status == TaskStatus.FAILED:
            state, current = "failed", None
        else:
            state, current = "idle", None
        counts = finished[name]
        runs = counts["completed"] + counts["failed"]
        agents.append(
            {
                "name": name,
                "title": agent.title,
                "kind": agent.kind,
                "status": state,
                "current_task": task_dict(current) if current else None,
                "last_completed_at": iso(last_done.completed_at) if last_done else None,
                "success_rate_7d": round(counts["completed"] / runs, 3) if runs else None,
                "runs_7d": runs,
            }
        )
    recent = tasks.order_by("-updated_at")[:30]
    return {
        "workflows_running": active.count(),
        "agents": agents,
        "recent_tasks": [task_dict(t) for t in recent],
    }
