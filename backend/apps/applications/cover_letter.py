"""Cover letters: a deterministic template and the strict validator every letter must pass.

Pure Python; no Django imports. The template only restates verified facts plus the job title and
company name. ``validate_letter`` is applied to template, AI, and user-edited text alike: it rejects
numbers, skills, names, and credentials that the verified facts do not contain, claims about the
company, and long passages copied from the job posting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from common.skills import find_skills_in_text

TONES = ("professional", "enthusiastic", "direct")
LENGTHS = ("short", "standard")
MAX_LETTER_CHARS = 5000
COPY_RUN_WORDS = 8


@dataclass(frozen=True)
class LetterFact:
    id: str
    type: str  # skill | experience | project | education | certification | achievement | summary
    text: str  # everything the fact states, used to check claims
    name: str = ""  # skill, project, degree, or certification name
    title: str = ""
    organization: str = ""
    technologies: tuple[str, ...] = ()


@dataclass(frozen=True)
class LetterContext:
    candidate_name: str
    job_title: str
    company_name: str
    facts: tuple[LetterFact, ...] = ()
    keywords: tuple[str, ...] = ()  # skill names the job asks for
    job_description: str = ""  # only used to detect copied passages


def clean_label(text: str, limit: int = 120) -> str:
    """One line of job-provided text, safe to place inside a sentence."""
    return " ".join(re.sub(r"[<>{}\x00-\x1f]", " ", text or "").split())[:limit].strip(" .")


def _skills_in(text: str) -> set[str]:
    return {m.skill.name for m in find_skills_in_text(text)}


def verified_skills(context: LetterContext) -> set[str]:
    names: set[str] = set()
    for fact in context.facts:
        names |= _skills_in(" ".join((fact.text, fact.name, *fact.technologies)))
        if fact.type == "skill" and fact.name:
            names.add(fact.name)
    return names


# Template ----------------------------------------------------------------------------------------


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def template_letter(context: LetterContext, *, tone: str = "professional", length: str = "standard") -> str:
    title, company = clean_label(context.job_title), clean_label(context.company_name)
    wanted = {k.lower() for k in context.keywords}
    skills = [f.name for f in context.facts if f.type == "skill" and f.name]
    skills.sort(key=lambda s: s.lower() not in wanted)  # stable: job-relevant skills first
    skills = list(dict.fromkeys(skills))[: 5 if length == "short" else 8]
    opening = {
        "professional": f"I am writing to apply for the {title} role at {company}.",
        "enthusiastic": f"I am excited to apply for the {title} role at {company}.",
        "direct": f"I am applying for the {title} role at {company}.",
    }.get(tone, f"I am writing to apply for the {title} role at {company}.")
    background: list[str] = []
    if skills:
        background.append(f"My verified skills include {_join(skills)}.")
    work: list[str] = []
    roles = [f for f in context.facts if f.type == "experience" and (f.title or f.organization)]
    for fact in roles[:1]:
        if fact.title and fact.organization:
            work.append(f"My experience includes working as {fact.title} at {fact.organization}.")
        else:
            work.append(f"My experience includes {fact.title or fact.organization}.")
    projects = [f for f in context.facts if f.type == "project" and f.name]
    projects.sort(key=lambda f: -len(wanted & {t.lower() for t in f.technologies}))
    for fact in projects[: 1 if length == "short" else 2]:
        used = _join(list(fact.technologies)[:5])
        work.append(f"I built the {fact.name} project" + (f" using {used}." if used else "."))
    study: list[str] = []
    if length != "short":
        for fact in [f for f in context.facts if f.type == "education" and f.name][:1]:
            study.append(f"My education includes {fact.name}.")
    closing = {
        "professional": "I would welcome the opportunity to discuss this role. Thank you for your time.",
        "enthusiastic": "I would be glad to discuss how I can contribute. Thank you for your time.",
        "direct": "I am available to discuss the role. Thank you.",
    }.get(tone, "I would welcome the opportunity to discuss this role. Thank you for your time.")
    paragraphs = [
        "Dear Hiring Team,",
        " ".join([opening, *background]),
        " ".join(work),
        " ".join(study),
        closing,
        "Sincerely,\n" + clean_label(context.candidate_name, 80),
    ]
    return "\n\n".join(p for p in paragraphs if p.strip())


# Validator ---------------------------------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_NUMBER_WORDS = re.compile(
    r"\b(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|forty|fifty|"
    r"hundreds?|thousands?|millions?|billions?|dozens?|double[ds]?|triple[ds]?|percent|twice|thrice|"
    r"several|numerous|decades?)\b",
    re.IGNORECASE,
)
_CREDENTIALS = re.compile(
    r"\b(?:certified|certifications?|certificate|ph\.?d|doctorate|mba|m\.?tech|b\.?tech|bachelor(?:'s)?|"
    r"master(?:'s)?|degree|graduate|diploma|award(?:ed|s)?|patents?|publications?|published|"
    r"senior|lead|led|principal|staff|architect(?:ed)?|director|manager|managed|managing|head of|founder|founded|"
    r"expert(?:ise)?|spearheaded|mentored|supervised|years? of)\b",
    re.IGNORECASE,
)
_COMPANY_CLAIM = re.compile(
    r"\b(?:industry[- ]leading|market[- ]leader|world[- ]class|renowned|cutting[- ]edge|award[- ]winning|"
    r"fast[- ]growing|innovative company|great culture)\b|"
    r"\b(?:your|the company'?s|their)\s+(?:company'?s\s+)?(?:mission|values|culture|products?|platform|vision|"
    r"reputation|innovations?|growth|leadership|awards?|technology|clients|customers|success|work in)\b",
    re.IGNORECASE,
)
_CAPITALIZED = re.compile(r"\b[A-Z][A-Za-z0-9&+#.'’-]*")
_SENTENCE_START = re.compile(r"(?:^|[.!?:]\s+|\n\s*[-•]?\s*)([A-Z][A-Za-z0-9&+#.'’-]*)")
_MARKUP = re.compile(r"[<>{}]|\*\*|\[[^\]]*\]")
_LINK = re.compile(r"https?://\S+|www\.\S+|\S+@\S+\.\w+")
_ALLOWED_NAMES_TEXT = (
    "i i'm i've i'd i'll dear hiring team manager sir madam sincerely regards best kind thank thanks yours "
    "faithfully hello hi"
)
_ALLOWED_NAMES = frozenset(_ALLOWED_NAMES_TEXT.split())
# Ordinary sentence openers. AI drafts may not start a sentence with any other unknown capitalized word.
_STARTERS_TEXT = (
    "a about after also although am an and apart as at because before beyond both but by during each for from "
    "given having here how if in it looking moreover most my of on one our outside over please since so some "
    "that the their these this those through throughout to together under we what when where which while with "
    "within would you your additionally currently furthermore recently building working worked built developed "
    "designed used using"
)
_STARTERS = frozenset(_STARTERS_TEXT.split())


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#]+", text.lower())


def _norm_name(word: str) -> str:
    word = word.lower().strip(".,;:!?'’-")
    for suffix in ("'s", "’s"):
        word = word.removesuffix(suffix)
    return word[:-1] if word.endswith("s") and len(word) > 3 else word


def _corpus(context: LetterContext) -> str:
    parts = [context.candidate_name, clean_label(context.job_title), clean_label(context.company_name)]
    for f in context.facts:
        parts.extend((f.text, f.name, f.title, f.organization, *f.technologies))
    return " ".join(p for p in parts if p)


def _copied(text: str, description: str, allowed: str) -> bool:
    source = _words(description)
    if len(source) < COPY_RUN_WORDS:
        return False

    def runs(words: list[str]) -> set[tuple[str, ...]]:
        return {tuple(words[i : i + COPY_RUN_WORDS]) for i in range(len(words) - COPY_RUN_WORDS + 1)}

    return bool((runs(_words(text)) & runs(source)) - runs(_words(allowed)))


def validate_letter(text: str, context: LetterContext, *, strict: bool = False) -> list[str]:
    """Reasons the letter may not be used. Empty means it passed. ``strict`` is for AI drafts."""
    if not text.strip():
        return ["The cover letter is empty."]
    findings: list[str] = []
    if len(text) > MAX_LETTER_CHARS:
        findings.append(f"The letter is longer than {MAX_LETTER_CHARS} characters.")
    corpus = _corpus(context)
    title, company = clean_label(context.job_title), clean_label(context.company_name)
    body = re.sub(r"^\s*Dear [^\n,:]{0,60}[,:]?", "", text)

    known_numbers = {n.replace(",", "") for n in _NUMBER.findall(corpus)}
    added = sorted({n.replace(",", "") for n in _NUMBER.findall(body)} - known_numbers)
    if added:
        findings.append(f"States numbers that are not in your verified profile: {', '.join(added[:4])}.")
    known_words = {w.lower() for w in _NUMBER_WORDS.findall(corpus)}
    words = sorted({w.lower() for w in _NUMBER_WORDS.findall(body)} - known_words)
    if words:
        findings.append(f"States quantities that are not in your verified profile: {', '.join(words[:4])}.")

    unknown_skills = sorted(_skills_in(body) - verified_skills(context) - _skills_in(f"{title} {company}"))
    if unknown_skills:
        findings.append(f"Mentions skills that are not in your verified profile: {', '.join(unknown_skills[:5])}.")

    known_credentials = {c.lower() for c in _CREDENTIALS.findall(corpus)}
    claimed = sorted({c.lower() for c in _CREDENTIALS.findall(body)} - known_credentials)
    if claimed:
        findings.append(
            f"Claims titles or credentials that are not in your verified profile: {', '.join(claimed[:4])}."
        )

    allowed = {_norm_name(w) for w in re.findall(r"[A-Za-z0-9&+#.'’-]+", corpus)} | _ALLOWED_NAMES
    skill_spans = [(m.start, m.end) for m in find_skills_in_text(body)]
    starts = {m.start(1) for m in _SENTENCE_START.finditer(body)}
    unknown_names: list[str] = []
    for match in _CAPITALIZED.finditer(body):
        if any(s <= match.start() < e for s, e in skill_spans):
            continue
        word = match.group(0).strip(".,;:'’-")
        if _norm_name(word) in allowed or word.lower() in allowed:
            continue
        if match.start() in starts and (not strict or word.lower() in _STARTERS):
            continue
        unknown_names.append(word)
    if unknown_names:
        findings.append(
            "Names organizations or things that are not in your verified profile or the job: "
            f"{', '.join(list(dict.fromkeys(unknown_names))[:4])}."
        )

    claims_company = bool(_COMPANY_CLAIM.search(body))
    if company:
        name = re.escape(company)
        claims_company = claims_company or bool(
            re.search(rf"\b{name}(?:'s|’s)\s|\b{name}\s+(?:is|has|was|builds|leads|offers|values)\b", body, re.I)
        )
    if claims_company:
        findings.append("Makes a claim about the company beyond its name and the role.")
    if _copied(body, context.job_description, corpus):
        findings.append("Copies a long passage from the job posting.")
    if _MARKUP.search(body):
        findings.append("Contains markup or placeholders.")
    links = [link.rstrip(".,;") for link in _LINK.findall(body)]
    if any(link not in corpus for link in links):
        findings.append("Contains a link or email address that is not in your verified profile.")
    return findings


def letter_mentions_role_and_company(text: str, job_title: str, company_name: str) -> list[str]:
    lowered = " ".join(text.lower().split())
    missing = []
    if clean_label(company_name).lower() not in lowered:
        missing.append("The letter does not name the company.")
    if clean_label(job_title).lower() not in lowered:
        missing.append("The letter does not name the role.")
    return missing
