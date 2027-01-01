"""Intent parser, profile loader, and preference loader."""

from __future__ import annotations

from typing import Any

from django.utils import timezone

from ai.intent.rules import parse_intent
from ai.matching.preferences import country_search_terms
from ai.prompts import load_prompt, user_request_block
from ai.schemas.contracts import ContractError, SearchIntent

from ..llm import CallRecord
from ..tools import ToolBox
from .base import Agent, AgentContext, AgentResult


class IntentParserAgent(Agent):
    name = "intent_parser"
    title = "Intent parser"
    description = "Turns your message into a structured search intent. Uses the LLM, with a rule-based fallback."
    kind = "hybrid"
    permissions = frozenset({"llm.generate"})
    timeout_s = 30
    max_attempts = 1

    def interpret(self, tools: ToolBox, message: str) -> tuple[SearchIntent, str, list[CallRecord], str | None]:
        """(intent, intent_source, call records, fallback reason). Never raises for LLM problems.

        ``intent_source`` is ``llm`` only when a real (non-mock) model produced a valid intent; the mock
        provider runs the same rules, so its result is labeled ``rules``.
        """
        rules = parse_intent(message)
        prompt = load_prompt("intent_parser")
        rendered = prompt.render(
            {"today": timezone.now().date().isoformat(), "user_request": user_request_block(message)}
        )
        if tools.call("llm.budget") < 2000:
            return rules, "rules", [], "daily_token_budget_reached"
        result, record, error = tools.call("llm.generate", prompt=prompt, rendered=rendered)
        if result is None:
            return rules, "rules", [record], error.code if error else "llm_failed"
        try:
            intent = SearchIntent.from_dict(result.output)
        except ContractError:
            record.status = "rejected_by_qa"
            return rules, "rules", [record], "llm_invalid_output"
        if not intent.roles and rules.roles:  # never lose a role the message plainly names
            intent.roles = rules.roles
            intent = intent.normalized()
        return intent, ("rules" if result.is_mock else "llm"), [record], None

    def run(self, ctx: AgentContext) -> AgentResult:
        # The intent is parsed when the chat message arrives; this task is created already completed.
        intent, source, records, reason = self.interpret(ctx.tools, ctx.workflow.user_message)
        ctx.llm_records.extend(records)
        return AgentResult({"intent": intent.to_dict(), "intent_source": source, "fallback_reason": reason}, "Parsed")


class ProfileLoaderAgent(Agent):
    name = "profile_loader"
    title = "Profile loader"
    description = "Loads only your verified profile facts (no contact details) for matching."
    permissions = frozenset({"profile.read_verified"})
    timeout_s = 30

    def run(self, ctx: AgentContext) -> AgentResult:
        snapshot = ctx.tools.call("profile.read_verified")
        warnings = []
        if not snapshot["verified_fact_ids"]:
            warnings.append(
                "Your profile has no verified facts, so matches cannot use your skills or experience. "
                "Review your extracted profile to verify them."
            )
            ctx.progress(warnings[0])
        elif not snapshot["skills"]:
            warnings.append("Your profile has no verified skills; skill matching will be weak.")
        snapshot["warnings"] = warnings
        summary = (
            f"Loaded {len(snapshot['verified_fact_ids'])} verified facts: {len(snapshot['skills'])} skills, "
            f"{len(snapshot['experience'])} experience entries, {len(snapshot['projects'])} projects."
        )
        return AgentResult(snapshot, summary)


def _search_locations(locations: list[str]) -> list[str]:
    """Locations as the source filter understands them ("Remote" also matches remote jobs)."""
    out: list[str] = []
    for loc in locations:
        if loc.lower().startswith("remote"):
            out.append("Remote")
        elif loc == "Delhi NCR":
            out.extend(["Delhi", "Gurugram", "Noida", "NCR"])
        else:
            out.append(loc)
    return list(dict.fromkeys(out))[:40]


class PreferenceLoaderAgent(Agent):
    name = "preference_loader"
    title = "Preference loader"
    description = "Combines your search profile with the request. Values in the request win."
    permissions = frozenset({"preferences.read"})
    timeout_s = 30

    def run(self, ctx: AgentContext) -> AgentResult:
        sp_id = str(ctx.workflow.search_profile_id) if ctx.workflow.search_profile_id else None
        prefs = ctx.tools.call("preferences.read", search_profile_id=sp_id)
        profile: dict[str, Any] = prefs["search_profile"] or {}
        intent = ctx.intent
        from_profile = not intent.roles
        roles = intent.roles or profile.get("target_titles") or []
        alternatives = intent.alternative_roles if intent.roles else (profile.get("alternative_titles") or [])
        if intent.roles:
            targets = {t.lower() for t in profile.get("target_titles") or []}
            if targets & {r.lower() for r in intent.roles}:  # the request is this profile's search
                alternatives = list(dict.fromkeys([*alternatives, *(profile.get("alternative_titles") or [])]))
        # Read from the message with the rules too, so it holds whichever parser produced the intent.
        message = getattr(ctx.workflow, "user_message", "") or ""
        notes = [*intent.notes, *parse_intent(message).notes]
        criteria = {
            "search_profile_id": profile.get("id"),
            "search_profile_name": profile.get("name"),
            "roles": roles,
            "alternative_roles": alternatives,
            "roles_from_profile": from_profile,
            "locations": intent.locations or profile.get("locations") or [],
            "work_modes": intent.work_modes or profile.get("work_modes") or [],
            # "Prioritize remote" ranks jobs; it does not remove the others.
            "work_modes_are_priority": bool(intent.work_modes)
            and any(n.startswith("Prefer ") and n.endswith(" positions") for n in notes),
            "countries": profile.get("countries") or [],
            "excluded_technologies": profile.get("excluded_technologies") or [],
            "industries": profile.get("industries") or [],
            "company_categories": profile.get("company_categories") or [],
            "target_companies": prefs["target_companies"],
            "preferred_salary": profile.get("preferred_salary"),
            "experience_levels": intent.experience_levels or profile.get("experience_levels") or [],
            "max_years_experience": intent.max_years_experience,
            "freshness_days": intent.freshness_days or profile.get("posting_freshness_days"),
            "target_count": intent.target_count,
            "required_skills": intent.required_skills or profile.get("required_skills") or [],
            "preferred_skills": intent.preferred_skills or profile.get("optional_skills") or [],
            "employment_types": profile.get("employment_types") or [],
            "min_salary": profile.get("min_salary"),
            "salary_currency": profile.get("salary_currency"),
            "work_authorization": profile.get("work_authorization") or "",
            "requires_sponsorship": profile.get("requires_sponsorship"),
            "company_include": intent.company_include,
            "company_exclude": sorted({*intent.company_exclude, *prefs["excluded_companies"]}),
            "skip_applied": intent.skip_applied,
            "notes": intent.notes,
        }
        # Wanted skills only widen a title search; on their own they would narrow an open one.
        skills = criteria["required_skills"] if roles else []
        search = {
            "keywords": list(dict.fromkeys([*roles, *alternatives, *skills]))[:20],
            "locations": _search_locations(criteria["locations"] or country_search_terms(criteria["countries"])),
            "freshness_days": criteria["freshness_days"],
            "countries": [] if criteria["locations"] else criteria["countries"],
        }
        origin = f"search profile {profile['name']!r}" if profile else "your request"
        summary = f"Searching for {', '.join(roles[:4]) or 'any role'} using {origin}" + (
            f"; {len(criteria['company_exclude'])} excluded companies." if criteria["company_exclude"] else "."
        )
        return AgentResult({"criteria": criteria, "search": search}, summary)
