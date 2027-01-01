"""QA review (independent checks) and the report compiler."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any

from django.db.models import Sum
from django.utils import timezone

from ai.matching.scoring import unsupported_claims
from ai.orchestrator.planner import LATER_OUTCOMES
from ai.prompts import load_prompt, structured_block, untrusted_block
from ai.schemas.contracts import ContractError, ReportNarrative
from apps.jobs.dedup import normalize_company, normalize_title
from apps.jobs.freshness import within_days

from ..models import LLMUsage
from .base import Agent, AgentContext, AgentResult
from .common import candidate_skill_names, location_ok, select_shortlist, shortlist_size
from .discovery import _parse_dt

CATEGORY_RANGES = {"strong": (80, 100), "good": (65, 79), "partial": (45, 64), "poor": (0, 44)}


def evaluated_reports(outputs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for key in sorted(k for k in outputs if k.startswith("match:batch-")):
        reports.extend(outputs[key].get("evaluated") or [])
    return reports


class QAReviewAgent(Agent):
    name = "qa_review"
    title = "Quality review"
    description = (
        "Checks the shortlist independently: verified facts only, valid scores, open jobs, no duplicates, "
        "and the request's locations and freshness honored. Its verdict cannot be overridden."
    )
    permissions = frozenset({"jobs.read", "profile.read_verified", "documents.read"})

    def run(self, ctx: AgentContext) -> AgentResult:
        outputs = ctx.outputs()
        criteria = outputs.get("load_preferences", {}).get("criteria") or {}
        settings = ctx.settings
        reports = evaluated_reports(outputs)
        size = shortlist_size(settings, criteria.get("target_count"))
        shortlist = select_shortlist(reports, min_score=int(settings.get("min_match_score", 45)), size=size)
        ids = [r["job_id"] for r in shortlist]
        jobs = {j["id"]: j for j in ctx.tools.call("jobs.read", ids=ids)}
        fresh = ctx.tools.call("profile.read_verified")  # re-read, not taken from upstream outputs
        verified = set(fresh["verified_fact_ids"])
        have = candidate_skill_names(fresh)
        years = (fresh.get("experience_months") or 0) / 12
        checks: list[dict[str, Any]] = []

        def check(name: str, passed: bool, detail: str) -> None:
            checks.append({"name": name, "passed": passed, "detail": detail[:500]})

        bad_cites = [r["job_id"] for r in shortlist if set(r.get("cited_fact_ids") or []) - verified]
        unsupported = []
        for r in shortlist:
            findings = unsupported_claims(
                [r.get("explanation") or "", *(r.get("reasons_for") or [])],
                candidate_skills=have,
                candidate_years=years,
                allowed_fact_ids=verified,
                cited_fact_ids=list(r.get("cited_fact_ids") or []),
                strength_texts=list(r.get("reasons_for") or []),
            )
            if findings:
                unsupported.append(r["job_id"])
        check(
            "verified_facts_only",
            not bad_cites and not unsupported,
            "Every shortlisted explanation cites only verified facts and skills you have."
            if not bad_cites and not unsupported
            else f"{len(set(bad_cites + unsupported))} shortlisted explanation(s) cite unverified facts or skills.",
        )
        bad_scores = [
            r["job_id"]
            for r in reports
            if not isinstance(r.get("score"), int)
            or not 0 <= r["score"] <= 100
            or (
                r["category"] in CATEGORY_RANGES
                and not CATEGORY_RANGES[r["category"]][0] <= r["score"] <= CATEGORY_RANGES[r["category"]][1]
            )
        ]
        check(
            "scores_in_range",
            not bad_scores,
            f"All {len(reports)} scores are 0-100 and match their category."
            if not bad_scores
            else f"{len(bad_scores)} invalid score(s).",
        )
        inactive = [
            i
            for i in ids
            if i not in jobs or jobs[i]["status"] in ("closed", "stale") or jobs[i]["user_state"] == "rejected"
        ]
        check(
            "jobs_still_active",
            not inactive,
            "Every shortlisted job is still open."
            if not inactive
            else f"{len(inactive)} shortlisted job(s) are closed, stale, rejected, or gone.",
        )
        keys = Counter(
            (normalize_company(jobs[i]["company_name"]), normalize_title(jobs[i]["title"])) for i in ids if i in jobs
        )
        dup_ids = len(ids) != len(set(ids)) or any(n > 1 for n in keys.values())
        check(
            "no_duplicate_jobs",
            not dup_ids,
            "No job appears twice in the shortlist."
            if not dup_ids
            else "The shortlist contains the same job more than once.",
        )
        wanted = criteria.get("locations") or []
        off_location = [i for i in ids if i in jobs and not location_ok(jobs[i], wanted)]
        unplaced = sum(
            1 for i in ids if i in jobs and not jobs[i]["location_text"] and jobs[i]["work_mode"] != "remote"
        )
        check(
            "intent_locations",
            not off_location,
            (
                f"No shortlisted job is outside {', '.join(wanted)}; location not stated for {unplaced}."
                if wanted and unplaced
                else f"All shortlisted jobs are in {', '.join(wanted)}."
                if wanted
                else "No location was requested."
            )
            if not off_location
            else f"{len(off_location)} shortlisted job(s) are outside the requested locations.",
        )
        freshness = criteria.get("freshness_days")
        now = timezone.now()
        stale = [
            i
            for i in ids
            if i in jobs
            and freshness
            and jobs[i]["posted_at"]  # an unstated date is not a mismatch
            and not within_days(_parse_dt(jobs[i]["posted_at"]), freshness, now)
        ]
        undated = sum(1 for i in ids if i in jobs and not jobs[i]["posted_at"])
        check(
            "intent_freshness",
            not stale,
            (
                f"No shortlisted job states a date older than {freshness} days; {undated} state no date."
                if freshness and undated
                else f"All shortlisted jobs were posted in the last {freshness} days."
                if freshness
                else "No posting age limit was requested."
            )
            if not stale
            else f"{len(stale)} shortlisted job(s) are older than {freshness} days.",
        )
        excluded = {normalize_company(c) for c in criteria.get("company_exclude") or []}
        in_excluded = [i for i in ids if i in jobs and normalize_company(jobs[i]["company_name"]) in excluded]
        check(
            "excluded_companies",
            not in_excluded,
            "No excluded company is in the shortlist."
            if not in_excluded
            else f"{len(in_excluded)} job(s) from excluded companies.",
        )
        failed_sources = [
            t.key.split(":", 1)[1] for t in ctx.workflow.tasks.filter(key__startswith="discover:", status="failed")
        ]
        check(
            "source_failures_reported",
            True,
            f"Failed sources listed in the report: {', '.join(failed_sources)}."
            if failed_sources
            else "No source failed.",
        )
        rejected = sum(len(outputs[k].get("qa_findings") or []) for k in outputs if k.startswith("match:batch-"))
        check(
            "llm_output_filter",
            True,
            f"{rejected} AI explanation(s) were rejected for unsupported claims and replaced."
            if rejected
            else "No AI explanation was rejected.",
        )
        if ctx.workflow.tasks.filter(key="resume_selection").exists():
            self._document_checks(ctx, outputs, check)
        passed = all(c["passed"] for c in checks)
        output = {"passed": passed, "checks": checks, "shortlist": ids, "failed_sources": failed_sources}
        failed = [c["name"] for c in checks if not c["passed"]]
        return AgentResult(output, "All checks passed." if passed else f"Failed checks: {', '.join(failed)}.")

    @staticmethod
    def _document_checks(ctx: AgentContext, outputs: dict[str, dict[str, Any]], check: Any) -> None:
        """Re-read every tailored draft and re-run its gates against the current verified facts."""
        generation_ids = [
            str(outputs[k]["generation_id"])
            for k in sorted(outputs)
            if k.startswith("tailor_resume:") and outputs[k].get("generation_id")
        ]
        reviewed = ctx.tools.call("documents.read", generation_ids=generation_ids) if generation_ids else []
        failed_steps = ctx.workflow.tasks.filter(key__startswith="tailor_resume:", status="failed").count()

        def gate_passed(review: dict[str, Any], key: str) -> bool:
            gates = (review.get("quality") or {}).get("gates") or []
            return any(g["key"] == key and g["passed"] for g in gates)

        untraced = [
            r["generation_id"]
            for r in reviewed
            if r["unverified_fact_ids"]
            or not gate_passed(r, "factual_accuracy")
            or not gate_passed(r, "skills_authenticity")
        ]
        check(
            "documents_verified_facts_only",
            not untraced,
            f"All {len(reviewed)} tailored resume(s) use only verified facts and verified skills."
            if not untraced
            else f"{len(untraced)} tailored resume(s) contain content that is not traceable to verified facts.",
        )
        blocked = [r["generation_id"] for r in reviewed if not (r.get("quality") or {}).get("passed")]
        detail = (
            f"All {len(reviewed)} tailored resume(s) pass the blocking quality gates."
            if not blocked
            else f"{len(blocked)} tailored resume(s) fail a blocking quality gate; review them before using them."
        )
        if failed_steps:
            detail += f" {failed_steps} tailoring step(s) failed and produced no resume."
        check("documents_quality_gates", not blocked, detail)


def _experience_text(criteria: dict[str, Any]) -> str | None:
    labels = {"fresher": "fresher", "early_career": "early career", "mid_level": "mid level", "senior": "senior"}
    parts = [labels[e] for e in criteria.get("experience_levels") or [] if e in labels]
    if criteria.get("max_years_experience") is not None:
        parts.append(f"up to {criteria['max_years_experience']} years")
    return ", ".join(parts) or None


class ReportCompilerAgent(Agent):
    name = "report_compiler"
    title = "Report compiler"
    description = (
        "Merges every step's results into one report and writes a short summary (LLM, with a template fallback)."
    )
    kind = "hybrid"
    permissions = frozenset({"jobs.read", "llm.generate"})

    def run(self, ctx: AgentContext) -> AgentResult:
        outputs = ctx.outputs()
        workflow = ctx.workflow
        criteria = outputs.get("load_preferences", {}).get("criteria") or {}
        profile = outputs.get("load_profile") or {}
        dedup = outputs.get("deduplicate") or {}
        prefilter = outputs.get("prefilter") or {}
        qa = outputs.get("qa_review") or {"passed": False, "checks": []}
        settings = ctx.settings
        reports = evaluated_reports(outputs)
        by_id = {r["job_id"]: r for r in reports}
        shortlist_ids = [i for i in qa.get("shortlist") or [] if i in by_id]
        other_ids = [
            r["job_id"]
            for r in sorted(reports, key=lambda r: (-r["score"], r["job_id"]))
            if r["job_id"] not in shortlist_ids
        ]
        jobs = {j["id"]: j for j in ctx.tools.call("jobs.read", ids=[*shortlist_ids, *other_ids[:50]])}
        tasks = list(workflow.tasks.all())

        sources = []
        for t in sorted((t for t in tasks if t.key.startswith("discover:")), key=lambda t: t.sort_order):
            out = t.output or {}
            sources.append(
                {
                    "key": t.input.get("source_key"),
                    "name": out.get("name") or t.title.removeprefix("Search "),
                    "status": out.get("status", t.status) if t.status == "completed" else t.status,
                    "fetched": int(out.get("fetched") or 0),
                    "new": int(out.get("new") or 0),
                    "error_code": out.get("error_code") if t.status == "completed" else (t.error or {}).get("code"),
                    "error_message": out.get("error_message")
                    if t.status == "completed"
                    else (t.error or {}).get("message"),
                }
            )
        for skipped in settings.get("skipped_sources") or []:
            sources.append(
                {k: skipped.get(k) for k in ("key", "name", "status", "fetched", "new", "error_code", "error_message")}
            )

        top_matches = []
        for job_id in shortlist_ids:
            r, j = by_id[job_id], jobs.get(job_id)
            if j is None:
                continue
            top_matches.append(
                {
                    "job_id": job_id,
                    "title": j["title"],
                    "company_name": j["company_name"],
                    "location_text": j["location_text"],
                    "work_mode": j["work_mode"],
                    "apply_url": j["apply_url"],
                    "posted_at": j["posted_at"],
                    "freshness_status": j["freshness_status"],
                    "score": r["score"],
                    "category": r["category"],
                    "matched_skills": r["matched_skills"],
                    "missing_required_skills": r["missing_required_skills"],
                    "reasons_for": r["reasons_for"],
                    "reasons_against": r["reasons_against"],
                    "explanation": r["explanation"],
                    "explanation_source": r["explanation_source"],
                    "confidence": r["confidence"],
                    **{
                        k: r[k]
                        for k in (
                            "required_skills_covered",
                            "preferred_skills_covered",
                            "wanted_skills",
                            "experience",
                            "location",
                            "employment",
                            "salary",
                            "project_evidence",
                            "eligibility_uncertainty",
                            "preferences",
                        )
                        if k in r
                    },
                }
            )
        min_score = int(settings.get("min_match_score", 45))
        other_evaluated = []
        for job_id in other_ids[:50]:
            r, j = by_id[job_id], jobs.get(job_id)
            if j is None:
                continue
            reason = (
                f"Fit estimate {r['score']} is below your minimum of {min_score}."
                if r["score"] < min_score
                else (r["reasons_against"][0] if r["reasons_against"] else "Ranked below the shortlist cut-off.")
            )
            other_evaluated.append(
                {
                    "job_id": job_id,
                    "title": j["title"],
                    "company_name": j["company_name"],
                    "score": r["score"],
                    "category": r["category"],
                    "primary_reason": reason,
                }
            )
        gaps = Counter(s for r in reports for s in r.get("missing_required_skills") or [])
        skill_gaps = [
            {"skill": s, "jobs_requiring": n} for s, n in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        ]

        attempted = [s for s in sources if s["status"] != "skipped"]
        stats = {
            "sources_searched": len(attempted),
            "sources_failed": sum(1 for s in attempted if s["status"] == "failed"),
            "jobs_fetched": int(dedup.get("jobs_fetched") or sum(s["fetched"] for s in sources)),
            "new_jobs": int(dedup.get("new_jobs") or sum(s["new"] for s in sources)),
            "duplicates_removed": int(dedup.get("duplicates_removed") or 0),
            "filtered_out": len(prefilter.get("filtered_out") or []),
            "evaluated": len(reports),
            "shortlisted": len(top_matches),
        }
        limitations = list(prefilter.get("limitations") or [])
        for key in sorted(outputs):
            if key.startswith("match:batch-"):
                limitations.extend(outputs[key].get("limitations") or [])
        limitations.extend(profile.get("warnings") or [])
        failed_batches = [t for t in tasks if t.key.startswith("match:batch-") and t.status != "completed"]
        if failed_batches:
            missing = sum(len(t.input.get("job_ids") or []) for t in failed_batches)
            limitations.append(
                f"{missing} job(s) could not be evaluated because a matching step failed; retry it to include them."
            )
        if "job_matching" not in (settings.get("enabled_agents") or ["job_matching"]):
            limitations.append("Job matching is turned off in your agent settings, so no job was scored.")
        target = criteria.get("target_count")
        cap = int(settings.get("max_shortlist") or 15)
        if target and target > cap:
            limitations.append(f"You asked for {target} jobs; the shortlist is capped at {cap} by your agent settings.")
        if target and len(top_matches) < min(target, cap):
            limitations.append(f"Only {len(top_matches)} job(s) met your minimum fit estimate of {min_score}.")
        provider = settings.get("provider") or {}
        if provider.get("is_mock"):
            limitations.append(
                "No AI model is configured (mock provider): explanations and the summary are generated from rules."
            )
        limitations.append(
            "Fit estimates are heuristics based on your verified profile, not predictions of interview or "
            "hiring outcomes."
        )

        skipped_outcomes = [{"outcome": o} for o in ctx.intent.outcomes if o in LATER_OUTCOMES]
        if any(t.key == "application_selection" for t in tasks):
            limitations.extend(self._application_limitations(outputs, tasks))
        interpretation = {
            "roles": list(criteria.get("roles") or []),
            "locations": list(criteria.get("locations") or []),
            "work_modes": list(criteria.get("work_modes") or []),
            "experience": _experience_text(criteria),
            "freshness_days": criteria.get("freshness_days"),
            "target_count": criteria.get("target_count"),
            "skills": list(
                dict.fromkeys([*(criteria.get("required_skills") or []), *(criteria.get("preferred_skills") or [])])
            ),
            "notes": list(criteria.get("notes") or []),
        }
        documents = self._documents(outputs)
        tailor_tasks = [t for t in tasks if t.key.startswith("tailor_resume:")]
        if any(t.key == "resume_selection" for t in tasks):
            selection = outputs.get("resume_selection") or {}
            if selection and int(selection.get("limit") or 0) == 0:
                limitations.append(
                    "Resume tailoring is turned off in your agent settings (maximum tailored resumes is 0)."
                )
            failed_tailoring = [t for t in tailor_tasks if t.status != "completed"]
            if failed_tailoring:
                limitations.append(
                    f"{len(failed_tailoring)} tailored resume(s) could not be prepared; retry the failed step."
                )
            if any(not d["quality_passed"] for d in documents):
                limitations.append("Some tailored resumes fail a quality check; open them to see why.")
        next_steps = (
            [{"title": "Review your shortlisted jobs", "href": "/jobs?ordering=-match_score"}] if top_matches else []
        )
        if documents:
            next_steps.append({"title": "Review tailored resumes", "href": "/resumes?tab=tailored"})
        applications = [
            {k: a[k] for k in ("application_id", "job_id", "title", "company_name", "readiness", "blockers")}
            for a in (outputs.get("approval_queue") or {}).get("applications") or []
        ]
        if applications:
            next_steps.append({"title": "Review applications", "href": "/applications?status=awaiting_approval"})
        if len(profile.get("verified_fact_ids") or []) < 5:
            next_steps.append({"title": "Verify more of your profile", "href": "/profile/review"})
        if any(s["error_code"] == "no_board_subscriptions" for s in sources):
            next_steps.append({"title": "Add company job boards to search", "href": "/jobs/sources"})
        next_steps.append({"title": "Adjust your search preferences", "href": "/profile/preferences"})

        narrative, source = self._narrative(
            ctx,
            interpretation,
            stats,
            sources,
            skill_gaps,
            qa,
            skipped_outcomes,
            top_matches,
            profile,
            len(dedup.get("listing_ids") or []),
        )
        records_tokens = [(r.input_tokens, r.output_tokens, r.model) for r in ctx.llm_records]
        cost = self._cost(workflow, records_tokens)
        report = {
            "headline": narrative["headline"],
            "overview": narrative["overview"],
            "narrative_source": source,
            "interpretation": interpretation,
            "stats": stats,
            "top_matches": top_matches,
            "other_evaluated": other_evaluated,
            "filtered_out": list(prefilter.get("filtered_out") or [])[:100],
            "skill_gaps": skill_gaps,
            "sources": sources,
            "qa": {"passed": bool(qa.get("passed")), "checks": list(qa.get("checks") or [])},
            "recommendations": narrative["recommendations"],
            "limitations": list(dict.fromkeys(limitations)),
            "skipped_outcomes": skipped_outcomes,
            "documents": documents,
            "applications": applications,
            "next_steps": next_steps,
            "cost": cost,
            "generated_at": timezone.now().isoformat(),
        }
        return AgentResult(
            {"report": report}, f"Report ready: {stats['shortlisted']} shortlisted of {stats['evaluated']} evaluated."
        )

    @staticmethod
    def _application_limitations(outputs: dict[str, dict[str, Any]], tasks: list[Any]) -> list[str]:
        notes = ["No application was submitted or approved; you review and approve each one yourself."]
        selection = outputs.get("application_selection") or {}
        if selection and int(selection.get("limit") or 0) == 0:
            notes.append("Application preparation is turned off in your agent settings.")
        notes.extend(
            out["skipped"]
            for key, out in sorted(outputs.items())
            if key.startswith("prepare_application:") and out.get("skipped")
        )
        prefixes = ("prepare_application:", "cover_letter:", "application_quality:")
        failed = [t for t in tasks if t.key.startswith(prefixes) and t.status == "failed"]
        if failed:
            notes.append(f"{len(failed)} application step(s) failed; retry them to finish those applications.")
        return notes

    @staticmethod
    def _documents(outputs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        """Tailored resume drafts from the tailoring tasks, in match order."""
        keys = sorted(
            (k for k in outputs if k.startswith("tailor_resume:")), key=lambda k: int(k.split(":", 1)[1] or 0)
        )
        documents = []
        for key in keys:
            out = outputs[key]
            if not out.get("generation_id"):
                continue
            documents.append(
                {
                    "job_id": out.get("job_id"),
                    "title": out.get("title") or "",
                    "company_name": out.get("company_name") or "",
                    "generation_id": out["generation_id"],
                    "decision": out.get("decision"),
                    "quality_passed": bool(out.get("quality_passed")),
                    "page_count": out.get("page_count"),
                    "changes_count": int(out.get("changes_count") or 0),
                    "gaps": list(out.get("gaps") or []),
                }
            )
        return documents

    def preview(self, output: dict[str, Any] | None) -> dict[str, Any] | None:
        report = (output or {}).get("report")
        if not report:
            return None
        return {"headline": report["headline"][:160], "stats": report["stats"], "qa_passed": report["qa"]["passed"]}

    @staticmethod
    def _deterministic(
        stats: dict[str, Any],
        interpretation: dict[str, Any],
        skill_gaps: list[dict[str, Any]],
        skipped: list[dict[str, Any]],
        qa: dict[str, Any],
        matched: int,
    ) -> dict[str, Any]:
        roles = ", ".join(interpretation["roles"][:3]) or "your target roles"
        n = stats["shortlisted"]
        headline = f"{n} shortlisted job{'s' if n != 1 else ''} for {roles}"
        overview = (
            f"Searched {stats['sources_searched']} source(s): {stats['jobs_fetched']} job(s) returned, "
            f"{matched} matched your search ({stats['new_jobs']} new to you). "
            f"Set aside {stats['duplicates_removed']} duplicate(s), filtered out {stats['filtered_out']}, "
            f"and evaluated {stats['evaluated']} against your verified profile; {n} made the shortlist."
        )
        if stats["sources_failed"]:
            overview += f" {stats['sources_failed']} source(s) failed and are listed below."
        if not qa.get("passed"):
            overview += " Some quality checks failed; review them before acting on these results."
        if skipped:
            overview += (
                " Requested steps that are not available yet: "
                + ", ".join(s["outcome"].replace("_", " ") for s in skipped)
                + ". Nothing was submitted or sent."
            )
        recs = []
        if n:
            recs.append("Open the top matches, read the gaps, and save the jobs you want to pursue.")
        for gap in skill_gaps[:2]:
            recs.append(
                f"{gap['skill']} is missing in {gap['jobs_requiring']} job(s); consider building and verifying "
                "evidence for it."
            )
        if not n:
            recs.append("Try broader roles or locations, or lower the minimum fit estimate in agent settings.")
        return {"headline": headline[:160], "overview": overview[:1200], "recommendations": recs[:6]}

    def _narrative(
        self,
        ctx: AgentContext,
        interpretation: dict[str, Any],
        stats: dict[str, Any],
        sources: list[dict[str, Any]],
        skill_gaps: list[dict[str, Any]],
        qa: dict[str, Any],
        skipped: list[dict[str, Any]],
        top_matches: list[dict[str, Any]],
        profile: dict[str, Any],
        matched: int,
    ) -> tuple[dict[str, Any], str]:
        fallback = self._deterministic(stats, interpretation, skill_gaps, skipped, qa, matched)
        if not ctx.settings.get("llm_explanations_enabled", True):
            return fallback, "deterministic"
        prompt = load_prompt("report_writer")
        skills = sorted({s["name"] for s in profile.get("skills") or []})
        data = {
            "interpretation": interpretation,
            "stats": stats,
            "failed_sources": [s["name"] for s in sources if s["status"] == "failed"],
            "skill_gaps": skill_gaps,
            "candidate_skills": skills,
            "qa_passed": bool(qa.get("passed")),
            "not_available_yet": skipped,
        }
        shortlist_text = "\n".join(
            f"- {m['title']} at {m['company_name']} (fit estimate {m['score']})" for m in top_matches[:10]
        )
        rendered = prompt.render(
            {
                "structured_input": structured_block(data),
                "shortlist": untrusted_block(
                    source="job_listings", id=str(ctx.workflow.pk), text=shortlist_text or "(none)"
                ),
            }
        )
        if ctx.tools.call("llm.budget") < len(rendered) // 4 + 800:
            return fallback, "deterministic"
        result, record, _error = ctx.tools.call("llm.generate", prompt=prompt, rendered=rendered)
        ctx.llm_records.append(record)
        if result is None:
            return fallback, "deterministic"
        try:
            narrative = ReportNarrative.from_dict(result.output)
        except ContractError:
            record.status = "rejected_by_qa"
            return fallback, "deterministic"
        findings = unsupported_claims(
            [narrative.headline, narrative.overview, *narrative.recommendations],
            candidate_skills=set(skills),
            candidate_years=(profile.get("experience_months") or 0) / 12,
            allowed_fact_ids=set(),
            cited_fact_ids=[],
        )
        claims_submission = any(
            w in f"{narrative.headline} {narrative.overview}".lower()
            for w in ("submitted", "applied for you", "sent your", "messages were sent")
        )
        if findings or claims_submission:
            record.status = "rejected_by_qa"
            return fallback, "deterministic"
        if result.is_mock:
            return fallback, "deterministic"
        return narrative.to_dict(), "llm"

    @staticmethod
    def _cost(workflow: Any, pending: list[tuple[int, int, str]]) -> dict[str, Any]:
        from ..llm import estimate_cost

        totals = LLMUsage.objects.filter(workflow=workflow).aggregate(
            i=Sum("input_tokens"), o=Sum("output_tokens"), c=Sum("estimated_cost_usd")
        )
        cost = Decimal(totals["c"] or 0) + sum((estimate_cost(m, i, o) for i, o, m in pending), Decimal(0))
        return {
            "input_tokens": int(totals["i"] or 0) + sum(i for i, _, _ in pending),
            "output_tokens": int(totals["o"] or 0) + sum(o for _, o, _ in pending),
            "estimated_cost_usd": str(cost.quantize(Decimal("0.000001"))),
        }
