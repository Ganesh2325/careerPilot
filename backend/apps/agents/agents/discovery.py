"""Job discovery (one task per source), deduplication, and the deterministic prefilter."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from ai.matching.preferences import hard_filter_reason
from ai.matching.scoring import score_job
from apps.jobs.dedup import normalize_company
from apps.jobs.freshness import within_days
from apps.jobs.sources import source_label

from ..errors import PermanentError, TransientError
from .base import Agent, AgentContext, AgentResult
from .common import candidate_from, job_from, location_ok, select_shortlist, shortlist_size

RETRYABLE_SOURCE_ERRORS = frozenset({"source_unavailable", "rate_limited", "internal_error"})


class JobDiscoveryAgent(Agent):
    name = "job_discovery"
    title = "Job discovery"
    description = "Searches one permitted job source and stores what it finds, with provenance."
    permissions = frozenset({"jobs.search_source", "jobs.write"})
    timeout_s = 300
    max_attempts = 2  # stays within the strictest provider limit (two requests a minute)

    def run(self, ctx: AgentContext) -> AgentResult:
        key = ctx.input["source_key"]
        search = ctx.output_of("load_preferences").get("search") or {}
        ctx.checkpoint()
        found = ctx.tools.call(
            "jobs.search_source",
            source_key=key,
            keywords=search.get("keywords") or [],
            locations=search.get("locations") or [],
            freshness_days=search.get("freshness_days"),
            max_jobs=ctx.input.get("max_jobs"),
        )
        result = found["result"]
        name = source_label(key)[0]
        if result["status"] == "failed":
            code = result.get("error_code") or "source_error"
            message = result.get("error_message") or f"{name} failed."
            if code in RETRYABLE_SOURCE_ERRORS:
                raise TransientError(message, code=code)
            raise PermanentError(message, code=code)
        output = {**result, "name": name, "updated": found["updated"], "listing_ids": found["listing_ids"]}
        summary = (
            f"{name}: {result['fetched']} fetched, {result['new']} new, {len(found['listing_ids'])} matched the search"
        )
        if result.get("error_code"):
            summary += f" ({result['error_code']})"
        return AgentResult(output, summary + ".")


class DeduplicationAgent(Agent):
    name = "deduplication"
    title = "Deduplication"
    description = "Summarizes exact merges and probable duplicates among the jobs this run found."
    permissions = frozenset({"jobs.read", "jobs.mark_duplicates"})

    def run(self, ctx: AgentContext) -> AgentResult:
        discovered = [(k, o) for k, o in ctx.outputs().items() if k.startswith("discover:")]
        seen: list[str] = []
        references = 0
        for _, out in sorted(discovered):
            references += len(out.get("listing_ids") or [])
            for listing_id in out.get("listing_ids") or []:
                if listing_id not in seen:
                    seen.append(listing_id)
        summary_data = ctx.tools.call("jobs.mark_duplicates", listing_ids=seen, since=ctx.workflow.created_at)
        suppressed: dict[str, str] = summary_data["suppressed"]
        candidates = [i for i in seen if i not in suppressed]
        removed = (references - len(seen)) + len(suppressed)
        output = {
            "listing_ids": seen,
            "candidates": candidates,
            "suppressed": suppressed,
            "probable_pairs": summary_data["probable_pairs"],
            "exact_merges": summary_data["exact_merges"],
            "duplicates_removed": removed,
            "jobs_fetched": sum(int(o.get("fetched") or 0) for _, o in discovered),
            "new_jobs": sum(int(o.get("new") or 0) for _, o in discovered),
        }
        return AgentResult(
            output,
            f"{len(seen)} unique jobs; {removed} duplicates set aside "
            f"({summary_data['exact_merges']} merged automatically, {len(suppressed)} probable).",
        )


_SENIOR = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director)\b", re.IGNORECASE)


def _parse_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _recency_key(job: dict[str, Any]) -> tuple[bool, float, str]:
    """Newest postings first, unknown posting dates last, ties by id."""
    posted = _parse_dt(job["posted_at"])
    return (posted is None, -posted.timestamp() if posted else 0.0, job["id"])


class PrefilterAgent(Agent):
    name = "prefilter"
    title = "Prefilter"
    description = (
        "Removes jobs you rejected, excluded companies, closed or stale jobs, old postings, and clear "
        "seniority mismatches."
    )
    permissions = frozenset({"jobs.read", "applications.read"})

    def run(self, ctx: AgentContext) -> AgentResult:
        dedup = ctx.output_of("deduplicate")
        criteria = ctx.output_of("load_preferences").get("criteria") or {}
        profile = ctx.output_of("load_profile")
        jobs = ctx.tools.call("jobs.read", ids=list(dedup.get("candidates") or []))
        months = profile.get("experience_months")
        years = (months or 0) / 12
        excluded = {normalize_company(c) for c in criteria.get("company_exclude") or []}
        include = {normalize_company(c) for c in criteria.get("company_include") or []}
        freshness = criteria.get("freshness_days")
        max_years = criteria.get("max_years_experience")
        kept: list[dict[str, Any]] = []
        filtered: list[dict[str, Any]] = []
        candidate = candidate_from(profile, criteria)
        applied: set[str] = set()
        if criteria.get("skip_applied"):
            applied = set(ctx.tools.call("applications.applied", job_ids=[j["id"] for j in jobs]))
        for job in jobs:
            reason = (
                ("You already applied to this job." if job["id"] in applied else None)
                or self._reason(job, excluded, include, freshness, years, max_years, criteria.get("locations") or [])
                or hard_filter_reason(job_from(job), candidate)
            )
            if reason:
                filtered.append(
                    {"job_id": job["id"], "title": job["title"], "company_name": job["company_name"], "reason": reason}
                )
            else:
                kept.append(job)
        kept.sort(key=_recency_key)
        limit = int(ctx.input.get("max_jobs") or ctx.settings.get("max_jobs_per_run") or 50)
        for job in kept[limit:]:
            filtered.append(
                {
                    "job_id": job["id"],
                    "title": job["title"],
                    "company_name": job["company_name"],
                    "reason": f"Over the limit of {limit} jobs per run.",
                }
            )
        kept = kept[:limit]

        # Rank with the deterministic score so LLM explanations go to the global shortlist only.
        scored = [
            {
                "job_id": j["id"],
                **{k: v for k, v in score_job(job_from(j), candidate).items() if k in ("score", "category")},
            }
            for j in kept
        ]
        settings = ctx.settings
        size = shortlist_size(settings, criteria.get("target_count"))
        llm_ids = [
            s["job_id"] for s in select_shortlist(scored, min_score=int(settings.get("min_match_score", 45)), size=size)
        ]
        limitations = []
        undated = sum(1 for j in kept if not j["posted_at"])
        if freshness and undated:
            limitations.append(f"{undated} job(s) were kept although their posting date is not stated.")
        output = {
            "kept": [j["id"] for j in kept],
            "filtered_out": filtered,
            "llm_job_ids": llm_ids,
            "limitations": limitations,
        }
        return AgentResult(output, f"Kept {len(kept)} of {len(jobs)} jobs; filtered out {len(filtered)}.")

    @staticmethod
    def _reason(
        job: dict[str, Any],
        excluded: set[str],
        include: set[str],
        freshness: int | None,
        years: float,
        max_years: int | None,
        locations: list[str],
    ) -> str | None:
        if job["user_state"] == "rejected":
            return "You rejected this job earlier."
        if job["company_key"] in excluded or normalize_company(job["company_name"]) in excluded:
            return "The company is in your excluded list."
        if include and normalize_company(job["company_name"]) not in include:
            return "Not one of the companies you asked for."
        if job["status"] == "closed":
            return "The job is closed."
        if job["status"] == "stale":
            return "No source has confirmed this job is open in the last 7 days."
        posted = _parse_dt(job["posted_at"])
        if freshness and posted is not None and not within_days(posted, freshness):
            return f"Posted more than {freshness} days ago."
        if locations and not job["location_text"] and not location_ok(job, locations):
            return "Location not stated by the posting, so it cannot be matched to your locations."
        if not location_ok(job, locations):
            return "Outside the locations you asked for."
        min_years = job.get("experience_min_years")
        if min_years is not None and _SENIOR.search(job["title"]) and min_years > years + 3:
            return f"Senior role asking for {min_years}+ years of experience."
        if min_years is not None and max_years is not None and min_years > max_years + 1:
            return f"Asks for {min_years}+ years; you asked for roles up to {max_years} years."
        return None
