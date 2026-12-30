"""Deterministic mock provider for tests, local development, and deployments without an LLM key.

It is labeled everywhere it appears (``provider="mock"``, ``is_mock=True``) and never imitates a real
model: each answer is built by simple rules from the structured data in the prompt.

- SearchIntent: the rule-based intent parser applied to the ``<user_request>`` block.
- MatchExplanation: restates the code-computed assessment in ``<structured_input>``; cites the facts
  whose skills were matched.
- ReportNarrative: a template filled from the stage counts in ``<structured_input>``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ai.intent.rules import parse_intent
from ai.prompts import extract_structured, extract_user_request
from ai.schemas.validate import validate

from .base import LLMInvalidOutput, LLMResult, Tier

MOCK_MODEL = "mock-deterministic-v1"


def _intent(prompt: str, data: Any) -> dict[str, Any]:
    return parse_intent(extract_user_request(prompt)).to_dict()


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _explanation(prompt: str, data: Any) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    assessment = data.get("assessment") or {}
    facts = data.get("candidate_facts") or []
    matched = [str(s) for s in assessment.get("matched_skills") or []]
    missing = [str(s) for s in assessment.get("missing_required_skills") or []]
    matched_keys = {s.lower() for s in matched}
    cited = [str(f["id"]) for f in facts if matched_keys & {str(s).lower() for s in f.get("skills") or []}][:20]
    reasons_for = [f"Your verified profile includes {skill}, which the job asks for." for skill in matched[:5]]
    reasons_against = [f"The job asks for {skill}, which is not in your verified profile." for skill in missing[:4]]
    exp = assessment.get("experience") or {}
    if exp.get("fit") == "below":
        reasons_against.append(_clip(str(exp.get("detail") or "Experience is below what the job asks for."), 300))
    score, category = assessment.get("score"), assessment.get("category")
    summary = f"Fit estimate {score}/100 ({category}). "
    summary += f"You match {len(matched)} of the skills this job asks for" + (
        f" ({', '.join(matched[:4])})." if matched else "."
    )
    if missing:
        summary += f" Missing required skills: {', '.join(missing[:4])}."
    return {
        "summary": _clip(summary, 600),
        "reasons_for": reasons_for[:5],
        "reasons_against": reasons_against[:5],
        "cited_fact_ids": cited,
        "cited_job_requirements": [_clip(f"Requires {s}", 200) for s in [*matched, *missing][:10]],
    }


def _narrative(prompt: str, data: Any) -> dict[str, Any]:
    data = data if isinstance(data, dict) else {}
    stats = data.get("stats") or {}
    shortlisted = int(stats.get("shortlisted") or 0)
    roles = ", ".join(str(r) for r in (data.get("interpretation") or {}).get("roles") or []) or "your target roles"
    headline = f"{shortlisted} shortlisted match{'es' if shortlisted != 1 else ''} for {roles}"
    overview = (
        f"Searched {stats.get('sources_searched', 0)} source(s) and found {stats.get('jobs_fetched', 0)} job(s). "
        f"Removed {stats.get('duplicates_removed', 0)} duplicate(s) and filtered out {stats.get('filtered_out', 0)}. "
        f"Evaluated {stats.get('evaluated', 0)} job(s) against your verified profile and shortlisted {shortlisted}."
    )
    if stats.get("sources_failed"):
        overview += f" {stats['sources_failed']} source(s) failed; see the sources list."
    recommendations = []
    if shortlisted:
        recommendations.append("Review the top matches and save the ones you want to pursue.")
    for gap in (data.get("skill_gaps") or [])[:2]:
        recommendations.append(f"Consider building evidence for {gap.get('skill')}, a frequent gap in these jobs.")
    if not shortlisted:
        recommendations.append("Broaden the locations or roles, or verify more skills in your profile.")
    return {"headline": _clip(headline, 160), "overview": _clip(overview, 1200), "recommendations": recommendations[:6]}


_RESPONDERS: dict[str, Callable[[str, Any], dict[str, Any]]] = {
    "SearchIntent": _intent,
    "MatchExplanation": _explanation,
    "ReportNarrative": _narrative,
}


class MockProvider:
    name = "mock"
    is_mock = True

    def model_for(self, tier: Tier) -> str:
        return MOCK_MODEL

    def generate_json(
        self,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        tier: Tier,
        temperature: float,
        timeout_s: float,
    ) -> LLMResult:
        responder = _RESPONDERS.get(str(schema.get("title")))
        if responder is None:
            raise LLMInvalidOutput("The mock provider has no rule for this schema.")
        output = responder(prompt, extract_structured(prompt))
        errors = validate(output, schema)
        if errors:
            raise LLMInvalidOutput(f"Mock output did not match the schema: {'; '.join(errors[:3])}")
        return LLMResult(
            output=output,
            provider=self.name,
            model=MOCK_MODEL,
            input_tokens=(len(system) + len(prompt)) // 4,
            output_tokens=len(str(output)) // 4,
            latency_ms=0,
            is_mock=True,
        )
