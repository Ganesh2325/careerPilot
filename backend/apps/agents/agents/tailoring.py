"""Resume tailoring (Phase 4): choose the jobs, then tailor one resume per job.

One agent runs two kinds of task:

- ``resume_selection`` (after every match batch): takes the same shortlist QA uses and selects the top
  ``max_tailored_resumes`` jobs that are still open. The engine then adds one ``tailor_resume:N`` task
  per selected job (``expand_tailoring``) and makes QA wait for them.
- ``tailor_resume:N``: calls the same service as ``POST /resumes/tailor/`` through the
  ``documents.write_draft`` tool. An identical earlier generation (same job, profile version, and
  options) is reused. It stores a draft only; nothing is submitted, sent, or approved.
"""

from __future__ import annotations

from typing import Any

from apps.core.exceptions import DomainError

from ..errors import PermanentError
from .base import Agent, AgentContext, AgentResult
from .common import select_shortlist, shortlist_size
from .review import evaluated_reports


def tailoring_limit(settings: dict[str, Any]) -> int:
    enabled = settings.get("enabled_agents")
    if enabled is not None and "resume_tailoring" not in enabled:
        return 0
    return max(0, min(10, int(settings.get("max_tailored_resumes", 3))))


class ResumeTailoringAgent(Agent):
    name = "resume_tailoring"
    title = "Resume tailoring"
    description = (
        "Tailors your resume to the best matches using only verified facts: reorders, and trims only to fit "
        "the page limit, with every change explained. Missing skills are reported as gaps, never added."
    )
    kind = "hybrid"
    phase = 4
    permissions = frozenset({"profile.read_verified", "jobs.read", "documents.write_draft", "llm.generate"})
    timeout_s = 120
    max_attempts = 2

    def run(self, ctx: AgentContext) -> AgentResult:
        if ctx.task.key == "resume_selection":
            return self._select(ctx)
        return self._tailor(ctx)

    def _select(self, ctx: AgentContext) -> AgentResult:
        outputs = ctx.outputs()
        settings = ctx.settings
        criteria = outputs.get("load_preferences", {}).get("criteria") or {}
        limit = tailoring_limit(settings)
        has_facts = bool(outputs.get("load_profile", {}).get("verified_fact_ids"))
        size = shortlist_size(settings, criteria.get("target_count"))
        shortlist = select_shortlist(
            evaluated_reports(outputs), min_score=int(settings.get("min_match_score", 45)), size=size
        )
        jobs = ctx.tools.call("jobs.read", ids=[r["job_id"] for r in shortlist]) if limit and has_facts else []
        open_jobs = [j["id"] for j in jobs if j["status"] not in ("closed", "stale") and j["user_state"] != "rejected"]
        selected = open_jobs[:limit]
        if limit == 0:
            summary = "Resume tailoring is turned off in your agent settings."
        elif not has_facts:
            summary = "No verified profile facts yet, so no resume was tailored."
        elif not shortlist:
            summary = "No shortlisted job to tailor a resume for."
        else:
            summary = f"Selected {len(selected)} of {len(shortlist)} shortlisted job(s) for tailored resumes."
        return AgentResult({"selected": selected, "limit": limit, "shortlisted": len(shortlist)}, summary)

    def _tailor(self, ctx: AgentContext) -> AgentResult:
        job_id = str(ctx.input.get("job_id") or "")
        ctx.checkpoint()
        try:
            result = ctx.tools.call("documents.write_draft", job_id=job_id, llm_records=ctx.llm_records)
        except DomainError as exc:  # for example the job was deleted or no fact is verified any more
            raise PermanentError(str(exc.detail), code=exc.error_code) from exc
        if result["status"] == "failed":
            error = result.get("error") or {}
            raise PermanentError(
                str(error.get("message") or "The resume could not be tailored."), code=str(error.get("code") or "")
            )
        label = f"{result['title']} at {result['company_name']}".strip()
        if result["decision"] == "reuse_original":
            summary = f"Your master resume already fits {label}; reused unchanged."
        else:
            summary = f"Tailored resume for {label}: {result['changes_count']} change(s)"
            summary += "." if result["quality_passed"] else "; a quality check needs your attention."
        if result["reused"]:
            summary += " (Reused an identical earlier draft.)"
        return AgentResult(result, summary)

    def preview(self, output: dict[str, Any] | None) -> dict[str, Any] | None:
        if not output:
            return None
        if "selected" in output:
            return {"selected": len(output["selected"]), "limit": output.get("limit")}
        return {
            "generation_id": output.get("generation_id"),
            "decision": output.get("decision"),
            "quality_passed": output.get("quality_passed"),
            "page_count": output.get("page_count"),
            "changes_count": output.get("changes_count"),
            "gaps": list(output.get("gaps") or [])[:10],
        }
