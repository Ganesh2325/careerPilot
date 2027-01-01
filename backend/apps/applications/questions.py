"""Standard application questions and sensitivity detection. Pure Python; no Django imports.

Sensitive questions (eligibility, demographics, legal declarations, pay, availability) are never
answered by guessing and never confirmed by CareerPilot. Detection errs towards sensitive: a false
positive costs one click, a false negative could send an unconfirmed legal statement.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

USER_KEY_PREFIX = "user_"
FIELD_TYPES = ("text", "email", "phone", "url", "textarea", "select", "checkbox", "radio", "file", "number", "date")

_SENSITIVE = re.compile(
    r"work\s*authori[sz]|authori[sz](?:ed|ation)|legal(?:ly)?\b|right\s+to\s+work|work\s+permit|\bvisa\b|sponsor|"
    r"citizen|nationalit|immigra|residen(?:t|cy)|disab|accommodat|impairment|veteran|military|"
    r"\bgender\b|\bsex\b|sexual|orientation|pronoun|transgender|\brace\b|racial|ethnic|religio|\bcaste\b|"
    r"categor(?:y|ies)\b|marital|married|pregnan|\bage\b|\bold\b|date\s+of\s+birth|\bdob\b|birth|"
    r"criminal|convict|felony|offen[cs]e|arrest|background\s+(?:check|verification)|drug\s+test|"
    r"declar|certify|attest|acknowledg|\bagree\b|consent|terms|\bbond\b|non[- ]?compete|"
    r"salary|compensation|\bctc\b|\bpay\b|remunerat|stipend|package|"
    r"notice\s+period|availab|start\s+date|joining|\bjoin\b|relocat|"
    r"^\s*i\s+(?:am|have|hereby|confirm|will)\b",
    re.IGNORECASE,
)


def is_sensitive(label: str) -> bool:
    return bool(_SENSITIVE.search(label or ""))


@dataclass(frozen=True)
class StandardQuestion:
    key: str
    label: str
    field_type: str
    required: bool = False
    sensitive: bool = False
    only_when_present: bool = False


STANDARD_QUESTIONS: tuple[StandardQuestion, ...] = (
    StandardQuestion("full_name", "Full name", "text", required=True),
    StandardQuestion("email", "Email address", "email", required=True),
    StandardQuestion("phone", "Phone number", "phone", required=True),
    StandardQuestion("location", "Current location", "text"),
    StandardQuestion("linkedin", "LinkedIn profile", "url", only_when_present=True),
    StandardQuestion("github", "GitHub profile", "url", only_when_present=True),
    StandardQuestion("portfolio", "Portfolio website", "url", only_when_present=True),
    StandardQuestion("years_experience", "Years of professional experience", "number"),
    StandardQuestion("work_authorization", "Work authorization", "text", sensitive=True),
    StandardQuestion("visa_sponsorship", "Do you need visa sponsorship?", "text", sensitive=True),
    StandardQuestion("notice_period", "Notice period", "text", sensitive=True),
    StandardQuestion("expected_salary", "Expected salary", "text", sensitive=True),
)
