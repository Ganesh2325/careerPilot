"""Optional LLM rephrasing of the most relevant bullets, and the deterministic validator that guards it.

The model receives only the candidate's own bullet texts (each tagged with its bullet id) and the
code-computed keyword list (canonical skill names). It never receives the job description, title, or
company, so text in a job posting cannot steer it.

``validate_rewrite`` rejects a rewrite that:

- adds a number, percentage, or currency amount (digits or number words) that the original lacks;
- adds a skill (``common.skills.find_skills_in_text``) that is not in the original bullet or in the
  technologies of the item it belongs to, or that is not among the candidate's verified skills;
- adds a capitalized name (an organization, product, or other proper noun) that is not in the original
  bullet or the item's heading and subheading;
- uses the first person ("I", "my", "me");
- is more than 1.4 times as long as the original;
- adds a leadership or ownership claim ("led", "managed", "owned", "spearheaded", ...) when the original
  has none;
- contains a URL, email address, or markup.

Rejected rewrites leave the original text in place and become findings. The validator is also re-run
by the factual-accuracy gate on every rephrased bullet, so a stored rewrite cannot bypass it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from common.skills import find_skills_in_text

from ..rendering.document import Item, ResumeDocument
from .keywords import JobKeywords, skills_in_text
from .master import canonical
from .tailor import Change, Relevance

MAX_REWRITES = 8
MAX_LENGTH_RATIO = 1.4
REWRITE_MAX_CHARS = 300

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_CURRENCY = re.compile(r"[$€£₹¥]|\b(?:usd|inr|eur|gbp|rs|lakhs?|crores?|lpa|ctc)\b", re.IGNORECASE)
_NUMBER_WORDS = re.compile(
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"hundreds?|thousands?|millions?|billions?|dozens?|double[ds]?|triple[ds]?|half|percent|twice|thrice|"
    r"several|multiple|numerous)\b",
    re.IGNORECASE,
)
_FIRST_PERSON_I = re.compile(r"(?<![A-Za-z])I(?![A-Za-z])")
_FIRST_PERSON = re.compile(r"\b(?:my|me|mine|myself)\b", re.IGNORECASE)
_LEADERSHIP = re.compile(
    r"\b(?:led|lead|leads|leading|managed|manage|manages|managing|owned|own|owns|owning|spearhead(?:ed|ing)?|"
    r"headed|directed|supervised|mentored|architected|founded|pioneered|single-handedly|expert|oversaw)\b",
    re.IGNORECASE,
)
_LINK_OR_MARKUP = re.compile(r"https?://|www\.|\S+@\S+|[<>{}]")
_CAPITALIZED = re.compile(r"\b[A-Z][A-Za-z0-9&+#.'’-]*")
_SENTENCE_START = re.compile(r"(?:^|[.!?;:]\s+)([A-Z][A-Za-z0-9&+#.'’-]*)")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def _words(pattern: re.Pattern[str], text: str) -> set[str]:
    return {m.group(0).lower() for m in pattern.finditer(text)}


def _norm_word(word: str) -> str:
    word = word.lower().strip(".,;:'’-")
    return word[:-1] if word.endswith("s") and len(word) > 3 else word


@dataclass(frozen=True)
class RewriteContext:
    """What a rewrite of one bullet may draw on besides the bullet itself."""

    heading: str = ""
    subheading: str = ""
    item_skills: frozenset[str] = frozenset()  # technologies/tags of the item, canonical
    verified_skills: frozenset[str] = frozenset()


def context_for(item: Item, verified_skills: set[str]) -> RewriteContext:
    return RewriteContext(
        heading=item.heading or "",
        subheading=item.subheading or "",
        item_skills=frozenset(canonical(t) for t in item.tags),
        verified_skills=frozenset(verified_skills),
    )


def validate_rewrite(original: str, rewrite: str, context: RewriteContext) -> list[str]:
    """Reasons to reject ``rewrite`` of ``original``. Empty means it is acceptable."""
    findings: list[str] = []
    text = " ".join(rewrite.split())
    if not text:
        return ["the rewrite is empty"]
    if len(text) > REWRITE_MAX_CHARS:
        findings.append(f"is longer than {REWRITE_MAX_CHARS} characters")
    if len(text) > MAX_LENGTH_RATIO * max(len(original), 1):
        findings.append("is more than 1.4 times as long as the original")

    added_numbers = sorted(_numbers(text) - _numbers(original))
    if added_numbers:
        findings.append(f"adds numbers not in the original ({', '.join(added_numbers[:3])})")
    if _words(_CURRENCY, text) - _words(_CURRENCY, original):
        findings.append("adds a currency amount not in the original")
    added_words = sorted(_words(_NUMBER_WORDS, text) - _words(_NUMBER_WORDS, original))
    if added_words:
        findings.append(f"adds quantities not in the original ({', '.join(added_words[:3])})")

    original_skills = skills_in_text(original)
    for skill in sorted(skills_in_text(text) - original_skills):
        if skill not in context.verified_skills:
            findings.append(f"adds {skill}, which is not in your verified skills")
        elif skill not in context.item_skills:
            findings.append(f"adds {skill}, which this entry does not mention")

    allowed = {
        _norm_word(w) for w in re.findall(r"[A-Za-z0-9&+#.'’-]+", f"{original} {context.heading} {context.subheading}")
    }
    skill_spans = [(m.start, m.end) for m in find_skills_in_text(text)]
    starts = {m.start(1) for m in _SENTENCE_START.finditer(text)}
    for match in _CAPITALIZED.finditer(text):
        if match.start() in starts or any(s <= match.start() < e for s, e in skill_spans):
            continue
        word = match.group(0)
        if word == "I":
            continue  # reported by the first-person rule
        if _norm_word(word) not in allowed:
            findings.append(f"adds the name '{word.strip('.,;:')}', which is not in the original")
            break

    if _FIRST_PERSON_I.search(text) or _FIRST_PERSON.search(text):
        findings.append("uses the first person")
    if _LEADERSHIP.search(text) and not _LEADERSHIP.search(original):
        findings.append("adds a leadership or ownership claim the original does not make")
    if _LINK_OR_MARKUP.search(text) and not _LINK_OR_MARKUP.search(original):
        findings.append("adds a link, email address, or markup")
    return findings


# Selection, prompt data, application -------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    bullet_id: str
    text: str
    item_id: str
    score: int


def select_bullets(document: ResumeDocument, keywords: JobKeywords, limit: int = MAX_REWRITES) -> list[Candidate]:
    """The most relevant bullets (at least one job keyword), best first, at most ``limit``."""
    rel = Relevance(keywords)
    found = []
    for position, (_, item, bullet) in enumerate(document.bullets()):
        score = rel.text(bullet.text)
        if score > 0 and bullet.source == "original":
            found.append((score, position, Candidate(bullet.id, bullet.text, item.id, score)))
    found.sort(key=lambda x: (-x[0], x[1]))
    return [c for _, _, c in found[:limit]]


def prompt_data(candidates: list[Candidate], keywords: JobKeywords) -> dict[str, Any]:
    """Everything the rephrasing prompt receives: bullet texts with ids, and keyword names."""
    return {
        "keywords": [k for k, _ in keywords.all()],
        "bullets": [{"bullet_id": c.bullet_id, "text": c.text} for c in candidates],
    }


@dataclass
class RewriteOutcome:
    changes: list[Change]
    findings: list[str]


def apply_rewrites(
    document: ResumeDocument,
    output: dict[str, Any],
    candidates: list[Candidate],
    *,
    keywords: JobKeywords,
    verified_skills: set[str],
) -> RewriteOutcome:
    """Validate the model's rewrites and turn accepted ones into ``bullet_rephrased`` changes."""
    wanted = {c.bullet_id: c for c in candidates}
    rel = Relevance(keywords)
    changes: list[Change] = []
    findings: list[str] = []
    seen: set[str] = set()
    for entry in output.get("rewrites") or []:
        bullet_id = str(entry.get("bullet_id") or "")
        text = " ".join(str(entry.get("text") or "").split())
        if bullet_id not in wanted or bullet_id in seen:
            findings.append("Ignored an AI rewrite for a bullet that was not offered for rephrasing.")
            continue
        seen.add(bullet_id)
        hit = document.find_bullet(bullet_id)
        if hit is None:
            continue
        _, item, bullet = hit
        if text == bullet.text:
            continue
        problems = validate_rewrite(bullet.text, text, context_for(item, verified_skills))
        if problems:
            label = item.heading or "an achievement"
            findings.append(
                f"Rejected an AI rewrite of a bullet in {label}: it {'; '.join(problems)}. Kept the original."
            )
            continue
        lead = rel.skills(text)
        reason = "Rephrased for clarity without adding facts"
        if lead:
            reason += (
                f"; it now leads with {', '.join(lead[:3])}, which the job asks for and the bullet already mentioned"
            )
        changes.append(
            Change(
                type="bullet_rephrased",
                section=next((s.key for s, i in document.items() if i.id == item.id), None),
                target_id=bullet_id,
                before=bullet.text,
                after=text,
                reason=reason + ".",
                fact_ids=[bullet.fact_id],
                source="llm",
                data={"text": text},
            )
        )
    return RewriteOutcome(changes=changes, findings=findings)
