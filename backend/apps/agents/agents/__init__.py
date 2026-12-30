"""Agent registry. Phase 3 agents run; later-phase agents are listed (disabled) so the UI can show them."""

from __future__ import annotations

from typing import Any

from .base import Agent, AgentContext, AgentResult, catalog_entry
from .discovery import DeduplicationAgent, JobDiscoveryAgent, PrefilterAgent
from .intake import IntentParserAgent, PreferenceLoaderAgent, ProfileLoaderAgent
from .matching import JobMatchingAgent
from .review import QAReviewAgent, ReportCompilerAgent

AGENTS: dict[str, Agent] = {
    a.name: a
    for a in (
        IntentParserAgent(),
        ProfileLoaderAgent(),
        PreferenceLoaderAgent(),
        JobDiscoveryAgent(),
        DeduplicationAgent(),
        PrefilterAgent(),
        JobMatchingAgent(),
        QAReviewAgent(),
        ReportCompilerAgent(),
    )
}

# Not implemented yet. Listed with their phase; they hold no tools and never run.
LATER_AGENTS: tuple[dict[str, Any], ...] = (
    {
        "name": "company_intelligence",
        "title": "Company intelligence",
        "description": "Researches companies from cited public sources.",
        "kind": "llm",
        "phase": 7,
        "timeout_s": 120,
    },
    {
        "name": "resume_tailoring",
        "title": "Resume tailoring",
        "description": "Tailors your resume to a job using only verified facts, with every change explained.",
        "kind": "hybrid",
        "phase": 4,
        "timeout_s": 120,
    },
    {
        "name": "cover_letter",
        "title": "Cover letter",
        "description": "Drafts cover letters from verified facts and cited company research.",
        "kind": "llm",
        "phase": 5,
        "timeout_s": 90,
    },
    {
        "name": "application_preparation",
        "title": "Application preparation",
        "description": "Prepares application packages for your per-application approval.",
        "kind": "hybrid",
        "phase": 5,
        "timeout_s": 90,
    },
    {
        "name": "recruiter_outreach",
        "title": "Recruiter outreach",
        "description": "Finds public recruiter contacts and drafts messages. Never sends anything.",
        "kind": "llm",
        "phase": 7,
        "timeout_s": 60,
    },
    {
        "name": "application_tracking",
        "title": "Application tracking",
        "description": "Tracks application status through a server-side state machine.",
        "kind": "deterministic",
        "phase": 5,
        "timeout_s": 10,
    },
    {
        "name": "interview_preparation",
        "title": "Interview preparation",
        "description": "Prepares interview material from the job, your facts, and company research.",
        "kind": "llm",
        "phase": 7,
        "timeout_s": 120,
    },
)
LATER_AGENT_TITLES = {a["name"]: a["title"] for a in LATER_AGENTS}


def agent_title(name: str) -> str:
    agent = AGENTS.get(name)
    return agent.title if agent else LATER_AGENT_TITLES.get(name, name)


def catalog(enabled_agents: list[str]) -> list[dict[str, Any]]:
    entries = [catalog_entry(a, enabled=a.name in enabled_agents) for a in AGENTS.values()]
    for later in LATER_AGENTS:
        entries.append({**later, "permissions": [], "max_attempts": 0, "enabled": False})
    return entries


__all__ = ["AGENTS", "LATER_AGENTS", "Agent", "AgentContext", "AgentResult", "agent_title", "catalog"]
