"""Job matching: deterministic score for every job, LLM explanation for shortlisted jobs, QA filter."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from django.conf import settings as django_settings
from django.utils import timezone

from ai.matching.preferences import LOCATION_NOT_STATED
from ai.matching.scoring import score_job, unsupported_claims
from ai.prompts import load_prompt, structured_block, untrusted_block
from ai.schemas.contracts import ContractError, MatchExplanation

from ..llm import estimate_tokens
from .base import Agent, AgentContext, AgentResult
from .common import candidate_from, candidate_skill_names, job_from, utc_date

TOKENS_PER_EXPLANATION = 500  # rough output allowance added to the prompt estimate


def candidate_facts(profile: dict[str, Any]) -> list[dict[str, Any]]:
    """ID-tagged facts for the prompt. No contact details exist in the snapshot to begin with."""
    facts: list[dict[str, Any]] = []
    for s in profile.get("skills") or []:
        facts.append({"id": s["fact_id"], "kind": "skill", "text": s["name"], "skills": [s["name"]]})
    for e in profile.get("experience") or []:
        dates = f"{e.get('start') or '?'} to {'present' if e.get('is_current') else e.get('end') or '?'}"
        kind = "internship" if e.get("is_internship") else "experience"
        text = f"{e.get('title') or ''} at {e.get('organization') or ''} ({dates}). " + " ".join(
            (e.get("bullets") or [])[:4]
        )
        facts.append({"id": e["fact_id"], "kind": kind, "text": text[:600], "skills": []})
    for p in profile.get("projects") or []:
        text = f"{p.get('name') or 'Project'}: " + " ".join((p.get("bullets") or [])[:3])
        facts.append(
            {"id": p["fact_id"], "kind": "project", "text": text[:600], "skills": list(p.get("technologies") or [])}
        )
    for c in profile.get("certifications") or []:
        facts.append({"id": c["fact_id"], "kind": "certification", "text": c["name"], "skills": []})
    return facts[:60]


def render_explanation_prompt(job: dict[str, Any], report: dict[str, Any], facts: list[dict[str, Any]]) -> str:
    prompt = load_prompt("match_explainer")
    data = {
        "job": {
            "id": job["id"],
            "location": job.get("location_text"),
            "work_mode": job.get("work_mode"),
            "experience_min_years": job.get("experience_min_years"),
            "experience_max_years": job.get("experience_max_years"),
        },
        "candidate_facts": facts,
        "assessment": {
            k: report[k]
            for k in (
                "score",
                "category",
                "matched_skills",
                "missing_required_skills",
                "missing_preferred_skills",
                "experience",
                "location",
            )
        },
    }
    # Eligibility answers (work authorization, sponsorship) are never sent; only whether the code flagged it.
    data["assessment"]["eligibility_unclear"] = bool(report["eligibility_concerns"])
    body = f"Title: {job['title']}\nCompany: {job['company_name']}\n\n{job.get('description_text') or ''}"
    return prompt.render(
        {
            "structured_input": structured_block(data),
            "job_description": untrusted_block(source="job_description", id=job["id"], text=body),
        }
    )


class JobMatchingAgent(Agent):
    name = "job_matching"
    title = "Job matching"
    description = (
        "Scores each job against your verified profile with fixed weights, then asks the LLM to explain the "
        "shortlisted ones. Explanations that cite unverified facts or skills you do not have are discarded."
    )
    kind = "hybrid"
    permissions = frozenset({"jobs.read", "matches.write", "llm.generate"})
    timeout_s = 180

    def run(self, ctx: AgentContext) -> AgentResult:
        profile = ctx.output_of("load_profile")
        criteria = ctx.output_of("load_preferences").get("criteria") or {}
        prefilter = ctx.output_of("prefilter")
        settings = ctx.settings
        llm_ids = set(prefilter.get("llm_job_ids") or [])
        jobs = ctx.tools.call("jobs.read", ids=list(ctx.input.get("job_ids") or []))
        candidate = candidate_from(profile, criteria)
        version = int(profile.get("profile_version") or ctx.workflow.profile_version)
        now = timezone.now()

        reports: dict[str, dict[str, Any]] = {}
        for job in jobs:
            ctx.checkpoint()
            reports[job["id"]] = score_job(
                job_from(job),
                candidate,
                profile_version=version,
                computed_at=now.isoformat(),
                today=utc_date(now),
            )

        limitations: list[str] = []
        qa_findings: list[dict[str, Any]] = []
        wanted = [j for j in jobs if j["id"] in llm_ids] if settings.get("llm_explanations_enabled", True) else []
        facts = candidate_facts(profile)
        prompts = {j["id"]: render_explanation_prompt(j, reports[j["id"]], facts) for j in wanted}
        if wanted:
            remaining = ctx.tools.call("llm.budget")
            allowed: list[dict[str, Any]] = []
            for job in wanted:
                cost = estimate_tokens(prompts[job["id"]]) + TOKENS_PER_EXPLANATION
                if cost <= remaining:
                    allowed.append(job)
                    remaining -= cost
            if len(allowed) < len(wanted):
                limitations.append(
                    f"Daily token budget reached: {len(wanted) - len(allowed)} explanation(s) in this batch are "
                    "deterministic instead of AI-written."
                )
            wanted = allowed
        ctx.checkpoint()

        prompt = load_prompt("match_explainer")
        results: dict[str, Any] = {}
        if wanted:
            workers = max(
                1, min(int(settings.get("concurrency") or 4), django_settings.AGENT_MAX_CONCURRENCY, len(wanted))
            )
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="match-llm") as pool:
                futures = {
                    j["id"]: pool.submit(ctx.tools.call, "llm.generate", prompt=prompt, rendered=prompts[j["id"]])
                    for j in wanted
                }
                results = {job_id: f.result() for job_id, f in futures.items()}
        ctx.checkpoint()

        allowed_ids = set(profile.get("verified_fact_ids") or [])
        have = candidate_skill_names(profile) | set(candidate.skills)
        failed_calls = 0
        for job_id, (result, record, _error) in results.items():
            ctx.llm_records.append(record)
            if result is None:
                failed_calls += 1
                continue
            try:
                explanation = MatchExplanation.from_dict(result.output)
            except ContractError:
                record.status = "rejected_by_qa"
                qa_findings.append({"job_id": job_id, "findings": ["output did not match the MatchExplanation schema"]})
                continue
            findings = unsupported_claims(
                [explanation.summary, *explanation.reasons_for],
                candidate_skills=have,
                candidate_years=candidate.years,
                allowed_fact_ids=allowed_ids,
                cited_fact_ids=explanation.cited_fact_ids,
                strength_texts=explanation.reasons_for,
            )
            if findings:
                record.status = "rejected_by_qa"
                qa_findings.append({"job_id": job_id, "findings": findings})
                continue
            if result.is_mock:
                continue  # the mock restates the deterministic assessment; keep the deterministic text
            report = reports[job_id]
            report["explanation"] = explanation.summary
            report["reasons_for"] = explanation.reasons_for
            # Code-found eligibility concerns and an unstated location stay visible, whatever the model wrote.
            unplaced = [r for r in report["reasons_against"] if r == LOCATION_NOT_STATED]
            report["reasons_against"] = list(
                dict.fromkeys([*report["eligibility_concerns"], *unplaced, *explanation.reasons_against])
            )[:5]
            report["cited_fact_ids"] = list(dict.fromkeys(explanation.cited_fact_ids))
            report["explanation_source"] = "llm"
        if failed_calls:
            limitations.append(
                f"The AI provider could not explain {failed_calls} job(s); deterministic explanations are shown."
            )
        if qa_findings:
            limitations.append(
                f"{len(qa_findings)} AI explanation(s) were discarded by the quality filter (unsupported claims); "
                "deterministic explanations are shown."
            )

        search_profile_id = criteria.get("search_profile_id")
        for job_id, report in reports.items():
            ctx.tools.call(
                "matches.write",
                listing_id=job_id,
                report=report,
                search_profile_id=search_profile_id,
                profile_version=version,
            )
        output = {
            "evaluated": [reports[j["id"]] for j in jobs],
            "qa_findings": qa_findings,
            "llm_calls": len(results),
            "llm_explanations": sum(1 for r in reports.values() if r["explanation_source"] == "llm"),
            "limitations": limitations,
        }
        top = max((r["score"] for r in reports.values()), default=None)
        summary = f"Evaluated {len(reports)} jobs" + (f"; best fit estimate {top}/100" if top is not None else "")
        return AgentResult(output, summary + ".")

    def preview(self, output: dict[str, Any] | None) -> dict[str, Any] | None:
        if not output:
            return None
        return {
            "evaluated": len(output.get("evaluated") or []),
            "scores": [r["score"] for r in (output.get("evaluated") or [])][:20],
            "llm_calls": output.get("llm_calls"),
            "llm_explanations": output.get("llm_explanations"),
            "qa_rejections": len(output.get("qa_findings") or []),
        }
