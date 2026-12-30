"""Deterministic planner: a validated SearchIntent and settings in, a task DAG out.

The LLM never writes the plan, so text in a request or a job posting cannot add steps. The same intent
and settings always give the same plan. Matching is expanded into batches once prefiltering knows
which jobs survive (``expand_matching``), and resume tailoring into one task per selected job once the
shortlist is known (``expand_tailoring``); both expansions are also plain code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ai.schemas.contracts import SearchIntent

STAGES: tuple[tuple[str, str], ...] = (
    ("understanding_request", "Understanding request"),
    ("loading_profile", "Loading candidate profile"),
    ("searching_jobs", "Searching jobs"),
    ("removing_duplicates", "Removing duplicates"),
    ("evaluating_matches", "Evaluating matches"),
    ("customizing_resumes", "Customizing resumes"),
    ("quality_checks", "Running quality checks"),
    ("compiling_report", "Compiling results"),
    ("later_phases", "Applications, outreach, interviews"),
)

# Outcomes a request can ask for that later phases deliver, with the agent and phase that will do it.
LATER_OUTCOMES: dict[str, tuple[str, int, str]] = {
    "prepare_applications": ("application_preparation", 5, "Prepare applications for your approval"),
    "find_contacts": ("recruiter_outreach", 7, "Find recruiters and hiring managers"),
    "draft_outreach": ("recruiter_outreach", 7, "Draft personalized outreach messages"),
    "interview_prep": ("interview_preparation", 7, "Prepare for interviews"),
}
MATCH_BATCH_SIZE = 10


@dataclass(frozen=True)
class SourceSpec:
    key: str
    name: str


@dataclass(frozen=True)
class PlanSettings:
    sources: tuple[SourceSpec, ...]
    max_jobs_per_run: int = 50


@dataclass(frozen=True)
class PlannedTask:
    key: str
    agent_name: str
    title: str
    stage: str
    depends_on: tuple[str, ...] = ()
    run_on_partial: bool = False
    input: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"
    summary: str = ""


def build_plan(intent: SearchIntent, settings: PlanSettings) -> list[PlannedTask]:
    discover = [
        PlannedTask(
            key=f"discover:{source.key}",
            agent_name="job_discovery",
            title=f"Search {source.name}",
            stage="searching_jobs",
            depends_on=("load_preferences",),
            input={"source_key": source.key, "max_jobs": settings.max_jobs_per_run},
        )
        for source in settings.sources
    ]
    # Resume selection waits for every match batch (added by expand_matching), then picks the jobs.
    tailoring = (
        [
            PlannedTask(
                key="resume_selection",
                agent_name="resume_tailoring",
                title="Choose jobs for tailored resumes",
                stage="customizing_resumes",
                depends_on=("prefilter",),
                run_on_partial=True,
            )
        ]
        if "tailor_resumes" in intent.outcomes
        else []
    )
    tasks = [
        PlannedTask(
            key="parse_intent",
            agent_name="intent_parser",
            title="Understand the request",
            stage="understanding_request",
            status="completed",
        ),
        PlannedTask(
            key="load_profile",
            agent_name="profile_loader",
            title="Load verified profile",
            stage="loading_profile",
            depends_on=("parse_intent",),
        ),
        PlannedTask(
            key="load_preferences",
            agent_name="preference_loader",
            title="Load search preferences",
            stage="loading_profile",
            depends_on=("parse_intent",),
        ),
        *discover,
        PlannedTask(
            key="deduplicate",
            agent_name="deduplication",
            title="Remove duplicate jobs",
            stage="removing_duplicates",
            depends_on=tuple(t.key for t in discover) or ("load_preferences",),
            run_on_partial=True,
        ),
        PlannedTask(
            key="prefilter",
            agent_name="prefilter",
            title="Filter out unsuitable jobs",
            stage="evaluating_matches",
            depends_on=("deduplicate", "load_profile"),
            input={"max_jobs": settings.max_jobs_per_run},
        ),
        *tailoring,
        # depends_on gains the match batches when prefiltering finishes (expand_matching), and the
        # tailoring tasks when resume selection finishes (expand_tailoring).
        PlannedTask(
            key="qa_review",
            agent_name="qa_review",
            title="Check results",
            stage="quality_checks",
            depends_on=("prefilter", *(t.key for t in tailoring)),
            run_on_partial=True,
        ),
        PlannedTask(
            key="compile_report",
            agent_name="report_compiler",
            title="Compile the report",
            stage="compiling_report",
            depends_on=("qa_review",),
        ),
    ]
    for outcome, (agent, phase, title) in LATER_OUTCOMES.items():
        if outcome in intent.outcomes:
            tasks.append(
                PlannedTask(
                    key=f"outcome:{outcome}",
                    agent_name=agent,
                    title=title,
                    stage="later_phases",
                    status="skipped",
                    summary=f"Available in Phase {phase}",
                    input={"outcome": outcome, "available_in_phase": phase},
                )
            )
    return tasks


def expand_matching(job_ids: list[str], batch_size: int = MATCH_BATCH_SIZE) -> list[PlannedTask]:
    """One match task per batch of at most ``batch_size`` jobs, in the prefilter's order."""
    batches = [job_ids[i : i + batch_size] for i in range(0, len(job_ids), batch_size)]
    return [
        PlannedTask(
            key=f"match:batch-{n}",
            agent_name="job_matching",
            title=f"Evaluate jobs {i * batch_size + 1}-{i * batch_size + len(batch)}",
            stage="evaluating_matches",
            depends_on=("prefilter",),
            input={"job_ids": batch, "batch": n},
        )
        for n, (i, batch) in enumerate(((i, b) for i, b in enumerate(batches)), start=1)
    ]


def expand_tailoring(job_ids: list[str]) -> list[PlannedTask]:
    """One resume tailoring task per selected job, best match first."""
    return [
        PlannedTask(
            key=f"tailor_resume:{n}",
            agent_name="resume_tailoring",
            title=f"Tailor resume for match #{n}",
            stage="customizing_resumes",
            depends_on=("resume_selection",),
            input={"job_id": job_id, "rank": n},
        )
        for n, job_id in enumerate(job_ids, start=1)
    ]
