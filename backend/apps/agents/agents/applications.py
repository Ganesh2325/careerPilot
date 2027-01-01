"""Applications in a workflow: choose jobs, prepare each package, check it, and queue it for approval.

- ``application_selection`` (after tailoring): picks the shortlisted open jobs not applied to yet.
- ``prepare_application:N`` -> ``cover_letter:N`` -> ``application_quality:N``: one chain per job, so
  one failure does not stop the others. Each step goes through the same services as the API.
- ``approval_queue``: reports what is waiting for the user, including duplicate warnings.

No agent holds a permission to approve, submit, or send; those do not exist as tools.
"""

from __future__ import annotations

from typing import Any

from apps.core.exceptions import DomainError

from ..errors import PermanentError
from .base import Agent, AgentContext, AgentResult
from .common import select_shortlist, shortlist_size
from .review import evaluated_reports
from .tailoring import tailoring_limit


def application_limit(settings: dict[str, Any]) -> int:
    enabled = settings.get("enabled_agents")
    if enabled is not None and "application_preparation" not in enabled:
        return 0
    return max(0, min(10, int(settings.get("max_applications_per_workflow", 3))))


def _call(ctx: AgentContext, name: str, **kwargs: Any) -> Any:
    try:
        return ctx.tools.call(name, **kwargs)
    except DomainError as exc:
        raise PermanentError(str(exc.detail), code=exc.error_code) from exc


def _upstream(ctx: AgentContext) -> dict[str, Any]:
    return ctx.output_of(f"prepare_application:{ctx.input.get('rank')}")


def _label(output: dict[str, Any]) -> str:
    return f"{output.get('title')} at {output.get('company_name')}"


class ApplicationPreparationAgent(Agent):
    name = "application_preparation"
    title = "Application preparation"
    description = (
        "Creates a draft application for each chosen job with a resume and the standard questions, filled only "
        "from verified facts and your own settings. You approve every application yourself."
    )
    kind = "hybrid"
    permissions = frozenset(
        {
            "applications.read",
            "applications.create_draft",
            "applications.update_draft",
            "applications.prepare_answers",
            "documents.write_draft",
            "profile.read_verified",
            "jobs.read",
            "llm.generate",
        }
    )
    timeout_s = 120
    max_attempts = 2

    def run(self, ctx: AgentContext) -> AgentResult:
        if ctx.task.key == "application_selection":
            return self._select(ctx)
        ctx.checkpoint()
        result = _call(
            ctx,
            "applications.prepare",
            job_id=str(ctx.input.get("job_id") or ""),
            criteria=ctx.output_of("load_preferences").get("criteria") or {},
            use_tailoring=tailoring_limit(ctx.settings) > 0,
            llm_records=ctx.llm_records,
        )
        if result.get("skipped"):
            return AgentResult(result, result["skipped"])
        summary = f"Draft application {result['reference']} for {_label(result)}"
        return AgentResult(result, summary + (" was already prepared." if result["reused"] else " prepared."))

    def _select(self, ctx: AgentContext) -> AgentResult:
        outputs = ctx.outputs()
        settings = ctx.settings
        criteria = outputs.get("load_preferences", {}).get("criteria") or {}
        limit = application_limit(settings)
        has_facts = bool(outputs.get("load_profile", {}).get("verified_fact_ids"))
        shortlist = select_shortlist(
            evaluated_reports(outputs),
            min_score=int(settings.get("min_match_score", 45)),
            size=shortlist_size(settings, criteria.get("target_count")),
        )
        ids = [r["job_id"] for r in shortlist]
        jobs = ctx.tools.call("jobs.read", ids=ids) if limit and has_facts else []
        applied = set(ctx.tools.call("applications.applied", job_ids=[j["id"] for j in jobs]))
        selected = [
            j["id"]
            for j in jobs
            if j["status"] not in ("closed", "stale") and j["user_state"] != "rejected" and j["id"] not in applied
        ][:limit]
        if limit == 0:
            summary = "Application preparation is turned off in your agent settings."
        elif not has_facts:
            summary = "No verified profile facts yet, so no application was prepared."
        elif not shortlist:
            summary = "No shortlisted job to prepare an application for."
        else:
            summary = f"Selected {len(selected)} of {len(shortlist)} shortlisted job(s) for applications."
        return AgentResult({"selected": selected, "limit": limit, "already_applied": len(applied)}, summary)


class CoverLetterAgent(Agent):
    name = "cover_letter"
    title = "Cover letter"
    description = (
        "Writes a cover letter from your verified facts and the job title and company. Every draft is checked; "
        "a template is used when no AI model is configured or a draft fails."
    )
    kind = "hybrid"
    permissions = frozenset(
        {"applications.read", "applications.update_draft", "documents.read_verified", "jobs.read", "llm.generate"}
    )
    timeout_s = 90
    max_attempts = 2

    def run(self, ctx: AgentContext) -> AgentResult:
        prepared = _upstream(ctx)
        if prepared.get("skipped") or not prepared.get("application_id"):
            return AgentResult({"skipped": True}, "No application to write a cover letter for.")
        if "cover_letter" not in (ctx.settings.get("enabled_agents") or ["cover_letter"]):
            return AgentResult({"skipped": True}, "Cover letters are turned off in your agent settings.")
        ctx.checkpoint()
        result = _call(
            ctx,
            "applications.write_cover_letter",
            application_id=prepared["application_id"],
            llm_records=ctx.llm_records,
        )
        if result["source"] is None:
            return AgentResult(result, f"No cover letter for {_label(prepared)}: verify more of your profile.")
        origin = {"llm": "AI draft", "template": "template", "user": "your own text"}[result["source"]]
        return AgentResult(result, f"Cover letter ready for {_label(prepared)} ({origin}).")


class ApplicationQualityAgent(Agent):
    name = "application_quality"
    title = "Application quality"
    description = (
        "Checks each application independently of any AI model and queues the ones that pass for your approval."
    )
    permissions = frozenset(
        {"applications.read", "applications.request_approval", "documents.read_verified", "jobs.read"}
    )

    def run(self, ctx: AgentContext) -> AgentResult:
        prepared = _upstream(ctx)
        if prepared.get("skipped") or not prepared.get("application_id"):
            return AgentResult({"skipped": True}, "No application to check.")
        result = _call(ctx, "applications.check", application_id=prepared["application_id"])
        if result["status"] == "awaiting_approval":
            summary = f"{_label(prepared)} passed the checks; approval requested."
        elif result["blockers"]:
            summary = f"{_label(prepared)} is not ready: {result['blockers'][0]}"
        else:
            summary = f"{_label(prepared)} needs no further check (status {result['status']})."
        return AgentResult(result, summary)


class ApplicationTrackingAgent(Agent):
    name = "application_tracking"
    title = "Application tracking"
    description = "Records the drafts this search created and reports the approval queue and duplicate warnings."
    permissions = frozenset({"applications.read"})
    timeout_s = 30

    def run(self, ctx: AgentContext) -> AgentResult:
        ids = [
            out["application_id"]
            for key, out in sorted(ctx.outputs().items())
            if key.startswith("prepare_application:") and out.get("application_id")
        ]
        rows = ctx.tools.call("applications.read", ids=ids)
        waiting = sum(1 for r in rows if r["status"] == "awaiting_approval")
        duplicates = sum(1 for r in rows if r["duplicate_warning"])
        summary = f"{len(rows)} application draft(s); {waiting} waiting for your approval; nothing was submitted."
        if duplicates:
            summary += f" {duplicates} may duplicate another application."
        return AgentResult({"applications": rows, "awaiting_approval": waiting}, summary)
