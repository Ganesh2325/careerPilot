"""Names shared by models, agents, and the API (no imports from the rest of the app)."""

from __future__ import annotations

SEARCH_AGENTS: tuple[str, ...] = (
    "intent_parser",
    "profile_loader",
    "preference_loader",
    "job_discovery",
    "deduplication",
    "prefilter",
    "job_matching",
    "qa_review",
    "report_compiler",
)
DOCUMENT_AGENTS: tuple[str, ...] = ("resume_tailoring",)
APPLICATION_AGENTS: tuple[str, ...] = (
    "application_preparation",
    "cover_letter",
    "application_quality",
    "application_tracking",
)
# Every agent that can run, in display order. ``enabled_agents`` must be a subset of this.
AVAILABLE_AGENTS: tuple[str, ...] = SEARCH_AGENTS + DOCUMENT_AGENTS + APPLICATION_AGENTS
# Turning these off would remove a safety or bookkeeping step, so they always run.
MANDATORY_AGENTS = (frozenset(SEARCH_AGENTS) - {"job_matching"}) | {"application_quality", "application_tracking"}


def default_enabled_agents() -> list[str]:
    return list(AVAILABLE_AGENTS)
