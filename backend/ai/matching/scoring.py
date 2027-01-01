"""Deterministic job-fit scoring.

The score is a fit estimate from the candidate's verified profile, not a prediction of interview or
hiring outcomes. It never reads or infers protected characteristics: the inputs below contain only
skills, dated experience, projects, location/work-mode/employment preferences, a salary floor, and the
user's own answers about work authorization.

Heuristics (documented in docs/AGENT_ARCHITECTURE.md):

- Required vs preferred skills: the description is split into sections at heading-like lines.
  "Requirements", "must have", "qualifications", "what you need" start a required section;
  "nice to have", "preferred", "bonus", "good to have", "plus" start a preferred section; a
  sentence that itself says "nice to have"/"preferred"/"is a plus" marks only its own skills as preferred. Skills
  outside any section are treated as required.
- Responsibilities: content words of the responsibilities section (or the whole description when there
  is none) overlapping with words in the candidate's experience and project bullets.
- Experience: candidate years from dated, non-internship verified experience against the stated range.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from common.skills import find_skills_in_text, lookup_skill

DISCLAIMER = "Fit estimate based on your verified profile. Not a prediction of interview or hiring outcomes."


@dataclass(frozen=True)
class ScoringWeights:
    required_skills: int = 30
    responsibilities: int = 20
    experience: int = 20
    projects: int = 10
    location: int = 10
    optional_skills: int = 10

    def __post_init__(self) -> None:
        if self.total != 100 or min(self.as_dict().values()) < 0:
            raise ValueError("Scoring weights must be non-negative and sum to 100.")

    @property
    def total(self) -> int:
        return sum(self.as_dict().values())

    def as_dict(self) -> dict[str, int]:
        return {
            "required_skills": self.required_skills,
            "responsibilities": self.responsibilities,
            "experience": self.experience,
            "projects": self.projects,
            "location": self.location,
            "optional_skills": self.optional_skills,
        }


DEFAULT_WEIGHTS = ScoringWeights()
COMPONENT_LABELS = {
    "required_skills": "Required skills",
    "responsibilities": "Responsibilities alignment",
    "experience": "Experience alignment",
    "projects": "Relevant projects",
    "location": "Location and employment preferences",
    "optional_skills": "Optional skills",
}


@dataclass(frozen=True)
class JobInput:
    id: str
    title: str
    description_text: str
    skills: tuple[str, ...] = ()
    experience_min_years: int | None = None
    experience_max_years: int | None = None
    location_text: str = ""
    work_mode: str = "unknown"
    employment_type: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    salary_currency: str | None = None
    salary_period: str | None = None
    company_name: str = ""
    posted_at: str | None = None  # stated by the source; never discovery or verification time
    company_keys: tuple[str, ...] = ()  # normalized names, for the excluded-company rule


@dataclass(frozen=True)
class Evidence:
    """One verified fact's text, for responsibilities and project matching."""

    fact_id: str
    text: str
    name: str = ""
    skills: tuple[str, ...] = ()


@dataclass(frozen=True)
class CandidateInput:
    skills: dict[str, str] = field(default_factory=dict)  # canonical skill name -> fact id
    experience_months: int | None = None
    experience: tuple[Evidence, ...] = ()
    projects: tuple[Evidence, ...] = ()
    preferred_locations: tuple[str, ...] = ()
    preferred_work_modes: tuple[str, ...] = ()
    preferred_employment_types: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()
    min_salary: int | None = None
    salary_currency: str | None = None  # min_salary and preferred_salary are annual
    work_authorization: str = ""
    requires_sponsorship: bool | None = None
    # Search preferences (see preferences.py). None of these are skills the candidate has.
    wanted_skills: tuple[str, ...] = ()
    excluded_technologies: tuple[str, ...] = ()
    countries: tuple[str, ...] = ()
    target_companies: tuple[str, ...] = ()
    industries: tuple[str, ...] = ()
    company_categories: tuple[str, ...] = ()
    experience_levels: tuple[str, ...] = ()
    preferred_salary: int | None = None
    freshness_days: int | None = None
    work_modes_are_priority: bool = False
    excluded_companies: tuple[str, ...] = ()  # normalized names

    @property
    def years(self) -> float | None:
        return None if self.experience_months is None else round(self.experience_months / 12, 1)


# Text helpers ----------------------------------------------------------------------------------

_REQUIRED_HEADING = re.compile(
    r"\b(requirements?|required|must[- ]haves?|qualifications?|what you(?:'ll)? need|what we(?:'re| are) looking for|"
    r"you (?:have|bring|should have)|skills|who you are|eligibility)\b",
    re.IGNORECASE,
)
_PREFERRED_HEADING = re.compile(
    r"\b(nice[- ]to[- ]haves?|preferred|bonus(?: points)?|good[- ]to[- ]haves?|pluses|plus points|"
    r"desirable|optional)\b",
    re.IGNORECASE,
)
_PREFERRED_INLINE = re.compile(
    r"\b(nice[- ]to[- ]have|preferred|is a plus|a plus|bonus|good to have|desirable|optional)\b", re.IGNORECASE
)
_RESP_HEADING = re.compile(
    r"\b(responsibilities|what you(?:'ll| will) do|the role|your role|day[- ]to[- ]day|about the job|you will)\b",
    re.IGNORECASE,
)
_DEMO_NOTICE = re.compile(r"^Demo data: this is a fictional job posting.*$", re.MULTILINE)
_ELIGIBILITY = re.compile(
    r"\b(work(?:ing)? authori[sz]ation|authori[sz]ed to work|right to work|eligible to work|work permit|"
    r"visa sponsorship|sponsorship|security clearance|clearance|citizenship|citizens? only|must be a (?:\w+ )?citizen|"
    r"green card|permanent resident)\b",
    re.IGNORECASE,
)
_NO_SPONSORSHIP = re.compile(r"\b(no|not|unable to|cannot|can't|without)\b[^.]{0,30}\bsponsor", re.IGNORECASE)
_SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director|architect)\b", re.IGNORECASE)
_STOPWORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "all",
        "also",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "being",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "during",
        "each",
        "etc",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "me",
        "more",
        "most",
        "must",
        "my",
        "no",
        "nor",
        "not",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "experience",
        "years",
        "year",
        "work",
        "working",
        "team",
        "teams",
        "role",
        "roles",
        "job",
        "jobs",
        "strong",
        "good",
        "great",
        "ability",
        "able",
        "using",
        "use",
        "used",
        "new",
        "including",
        "within",
        "across",
        "company",
        "demo",
        "data",
        "fictional",
        "posting",
        "testing",
        "demos",
        "real",
        "will",
        "you'll",
        "we're",
        "join",
        "help",
        "build",
        "building",
        "knowledge",
        "understanding",
        "plus",
        "preferred",
        "required",
        "requirements",
        "responsibilities",
        "skills",
    ]
)
_TOKEN = re.compile(r"[a-z][a-z0-9+#.]{2,}")


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def content_terms(text: str) -> set[str]:
    return {_stem(t.rstrip(".")) for t in _TOKEN.findall(text.lower()) if t.rstrip(".") not in _STOPWORDS}


def canonical_skill(name: str) -> str:
    skill = lookup_skill(name)
    return skill.name if skill else " ".join(name.split())


def _skills_in(text: str) -> list[str]:
    return [m.skill.name for m in find_skills_in_text(text)]


@dataclass
class SplitDescription:
    required: list[str]
    preferred: list[str]
    responsibilities_text: str
    has_sections: bool
    required_text: str = ""


def split_requirements(description: str, title: str = "", listed_skills: tuple[str, ...] = ()) -> SplitDescription:
    """Separate required from preferred skills using headings and inline phrases."""
    text = _DEMO_NOTICE.sub("", description)
    required: dict[str, None] = {}
    preferred: dict[str, None] = {}
    responsibilities: list[str] = []
    required_lines: list[str] = []
    mode = "none"
    has_sections = False
    for raw in text.splitlines():
        line = raw.strip(" \t-•*·")
        if not line:
            continue
        heading = len(line) <= 60 and not line.endswith(".")
        if heading and _PREFERRED_HEADING.search(line):
            mode, has_sections = "preferred", True
        elif heading and _REQUIRED_HEADING.search(line):
            mode, has_sections = "required", True
        elif heading and _RESP_HEADING.search(line):
            mode, has_sections = "responsibilities", True
        for sentence in re.split(r"(?<=[.!?;])\s+", line):
            target = preferred if mode == "preferred" or _PREFERRED_INLINE.search(sentence) else required
            if target is required:
                required_lines.append(sentence)
            for s in _skills_in(sentence):
                target.setdefault(s, None)
        if mode in {"responsibilities", "none"}:
            responsibilities.append(line)
    for s in [*_skills_in(title), *(canonical_skill(x) for x in listed_skills)]:
        if s not in preferred:
            required.setdefault(s, None)
    req = list(required)
    pref = [s for s in preferred if s not in required]
    return SplitDescription(req, pref, "\n".join(responsibilities), has_sections, "\n".join(required_lines))


# Scoring ---------------------------------------------------------------------------------------


def _norm_place(text: str) -> str:
    text = text.lower().replace("bangalore", "bengaluru").replace("gurgaon", "gurugram").replace("bombay", "mumbai")
    return " ".join(re.findall(r"[a-z0-9]+", text))


_REMOTE_WORDS = re.compile(r"\bremote\b", re.IGNORECASE)


_INDIAN_PLACES = (
    "india",
    "bengaluru",
    "hyderabad",
    "pune",
    "chennai",
    "mumbai",
    "delhi",
    "gurugram",
    "noida",
    "kolkata",
    "ahmedabad",
    "kochi",
    "jaipur",
    "indore",
    "coimbatore",
    "chandigarh",
)
_OPEN_REGIONS = re.compile(r"\b(worldwide|anywhere|global)\b")


def location_matches(job_location: str, job_work_mode: str, wanted: str) -> bool:
    """One preferred location against a job. "Remote" / "Remote (India)" also match remote jobs."""
    place = _norm_place(job_location)
    want = _norm_place(wanted)
    wants_india = any(city in want for city in _INDIAN_PLACES)
    # A remote job open to any country, or to Asia, can be done from the wanted place.
    open_to_wanted = bool(_OPEN_REGIONS.search(place)) or (
        wants_india and bool(re.search(r"\b(asia|apac|india)\b", place))
    )
    if job_work_mode == "remote" and open_to_wanted:
        return True
    if "india" in want.split() and any(city in place for city in _INDIAN_PLACES):
        return True
    if _REMOTE_WORDS.search(wanted):
        region = _norm_place(_REMOTE_WORDS.sub("", wanted))
        if job_work_mode == "remote" or "remote" in place:
            return not region or region in place or not re.search(r"[a-z]", place.replace("remote", ""))
        return False
    if want == "delhi ncr":
        return any(c in place for c in ("delhi", "ncr", "gurugram", "noida", "ghaziabad", "faridabad"))
    return bool(want) and want in place


def _experience_component(job: JobInput, candidate: CandidateInput) -> tuple[float, dict[str, Any], list[str]]:
    years = candidate.years
    low, high = job.experience_min_years, job.experience_max_years
    senior_title = bool(_SENIOR_TITLE.search(job.title))
    evidence: list[str] = []
    if low is None and high is None:
        fit, score = "unknown", 0.6
        detail = "The job does not state an experience requirement."
    elif years is None:
        if (low or 0) == 0:
            fit, score, detail = "meets", 0.9, "The job accepts candidates without prior experience."
        else:
            fit, score = "unknown", 0.4
            detail = f"The job asks for {low}+ years; your verified profile has no dated full-time experience."
    else:
        need = low or 0
        gap = need - years
        if gap <= 0:
            if high is not None and years > high + 2:
                fit, score = "above", 0.7
                detail = f"You have about {years:g} years; the job targets {need}-{high} years."
            else:
                fit, score = "meets", 1.0
                wanted = f"{need}-{high}" if high is not None else f"{need}+"
                detail = f"You have about {years:g} years; the job asks for {wanted} years."
        else:
            fit = "below"
            score = 0.6 if gap <= 1 else 0.35 if gap <= 2 else 0.15 if gap <= 4 else 0.0
            detail = f"The job asks for {need}+ years; you have about {years:g} years."
    if senior_title and (years is None or years < 3):
        score = min(score, 0.2)
        if fit != "below":
            fit = "below" if years is not None else fit
        detail += " The title indicates a senior-level role."
    evidence.append(detail)
    info = {
        "required_min_years": low,
        "required_max_years": high,
        "candidate_years": years,
        "fit": fit,
        "detail": detail,
    }
    return score, info, evidence


def score_job(
    job: JobInput,
    candidate: CandidateInput,
    *,
    weights: ScoringWeights = DEFAULT_WEIGHTS,
    profile_version: int = 0,
    computed_at: str = "",
    today: date | None = None,
) -> dict[str, Any]:
    """Return a MatchReport dict (docs/api-reference.md). Deterministic for the same inputs."""
    from . import preferences  # preferences builds on the helpers above

    checks = preferences.evaluate(job, candidate, today=today)
    by_preference = {c.preference: c for c in checks}
    split = split_requirements(job.description_text, job.title, job.skills)
    have = {canonical_skill(name): fact_id for name, fact_id in candidate.skills.items()}
    for ev in (*candidate.projects, *candidate.experience):
        for s in ev.skills:
            have.setdefault(canonical_skill(s), ev.fact_id)
    cited: dict[str, None] = {}

    matched_required = [s for s in split.required if s in have]
    missing_required = [s for s in split.required if s not in have]
    matched_preferred = [s for s in split.preferred if s in have]
    missing_preferred = [s for s in split.preferred if s not in have]
    for s in (*matched_required, *matched_preferred):
        cited.setdefault(have[s], None)

    components: list[dict[str, Any]] = []

    def add(key: str, fraction: float, evidence: list[str]) -> None:
        fraction = max(0.0, min(1.0, fraction))
        components.append(
            {
                "key": key,
                "label": COMPONENT_LABELS[key],
                "weight": weights.as_dict()[key],
                "score": round(fraction * 100),
                "evidence": [e[:300] for e in evidence[:6]],
            }
        )

    # Required skills
    if split.required:
        req_fraction = len(matched_required) / len(split.required)
        req_evidence = [f"Matched {len(matched_required)} of {len(split.required)} required skills."]
        if matched_required:
            req_evidence.append("Matched: " + ", ".join(matched_required))
        if missing_required:
            req_evidence.append("Missing: " + ", ".join(missing_required))
    else:
        req_fraction, req_evidence = 0.5, ["The description names no specific required skills."]
    add("required_skills", req_fraction, req_evidence)

    # Responsibilities
    job_terms = content_terms(split.responsibilities_text) - {t.lower() for t in split.required}
    cand_terms: dict[str, str] = {}
    for ev in (*candidate.experience, *candidate.projects):
        for term in content_terms(f"{ev.name} {ev.text}"):
            cand_terms.setdefault(term, ev.fact_id)
    overlap = sorted(job_terms & set(cand_terms))
    if job_terms:
        resp_fraction = len(overlap) / max(1, min(len(job_terms), 12)) * 1.5
        resp_evidence = [f"{len(overlap)} responsibility terms also appear in your experience or projects."]
        if overlap:
            resp_evidence.append("Shared terms: " + ", ".join(overlap[:10]))
            for term in overlap[:10]:
                cited.setdefault(cand_terms[term], None)
    else:
        resp_fraction, resp_evidence = 0.5, ["The description lists no responsibilities to compare."]
    add("responsibilities", resp_fraction, resp_evidence)

    # Experience
    exp_fraction, experience, exp_evidence = _experience_component(job, candidate)
    add("experience", exp_fraction, exp_evidence)

    # Projects
    job_skills = set(split.required) | set(split.preferred)
    relevant = [p for p in candidate.projects if job_skills & {canonical_skill(s) for s in p.skills}]
    if candidate.projects:
        proj_fraction = min(1.0, len(relevant) / 2)
        proj_evidence = [
            f"{p.name or 'Project'} uses {', '.join(sorted(job_skills & {canonical_skill(s) for s in p.skills}))}"
            for p in relevant[:4]
        ] or ["None of your verified projects use the skills this job names."]
        for p in relevant:
            cited.setdefault(p.fact_id, None)
    else:
        proj_fraction, proj_evidence = 0.0, ["No verified projects in your profile."]
    add("projects", proj_fraction, proj_evidence)

    # Location, work mode, employment type
    parts: list[float] = []
    loc_evidence: list[str] = []
    location_fit: bool | None = None
    place = by_preference.get("locations") or by_preference.get("countries")
    if place:
        location_fit = {preferences.MATCH: True, preferences.MISMATCH: False}.get(place.status)
        loc_detail = place.detail
        if place.preference == "locations":  # an unstated location is neutral, not a miss
            parts.append({True: 1.0, False: 0.0, None: 0.5}[location_fit])
    else:
        loc_detail = "No location preference set."
    loc_evidence.append(loc_detail)
    if candidate.preferred_work_modes:
        if job.work_mode in candidate.preferred_work_modes:
            parts.append(1.0)
            loc_evidence.append(f"Work mode {job.work_mode} matches your preference.")
        elif job.work_mode == "unknown":
            parts.append(0.5)
            loc_evidence.append("The posting does not state the work mode.")
        else:
            parts.append(0.0)
            loc_evidence.append(f"Work mode {job.work_mode} is not one of your preferred modes.")
    employment = by_preference.get("employment_types")
    if employment and employment.status != preferences.NOT_STATED:
        parts.append(1.0 if employment.status == preferences.MATCH else 0.0)
        loc_evidence.append(employment.detail)
    add("location", sum(parts) / len(parts) if parts else 0.5, loc_evidence)

    # Optional skills
    if split.preferred:
        opt_fraction = len(matched_preferred) / len(split.preferred)
        opt_evidence = [f"Matched {len(matched_preferred)} of {len(split.preferred)} nice-to-have skills."]
    else:
        wanted = {canonical_skill(s) for s in candidate.preferred_skills}
        hits = sorted(wanted & job_skills & set(have))
        if wanted:
            opt_fraction = min(1.0, len(hits) / min(3, len(wanted)))
            opt_evidence = [
                f"The job uses {len(hits)} of your preferred technologies" + (f": {', '.join(hits)}." if hits else ".")
            ]
        else:
            opt_fraction, opt_evidence = 0.5, ["The job lists no nice-to-have skills."]
    add("optional_skills", opt_fraction, opt_evidence)

    score = round(sum(c["weight"] * c["score"] / 100 for c in components))
    preference_bonus = preferences.bonus(checks)
    score = max(0, min(100, score + preference_bonus))

    # Salary (shown, not scored)
    salary: dict[str, Any] = {"fit": None, "detail": "The posting does not state a salary."}
    salary_check = by_preference.get("min_salary")
    if salary_check:
        fits = {preferences.MATCH: True, preferences.MISMATCH: False}
        salary = {"fit": fits.get(salary_check.status), "detail": salary_check.detail}
    elif job.salary_max is not None or job.salary_min is not None:
        salary = {"fit": None, "detail": "You have not set a minimum salary."}

    # Eligibility
    concerns: list[str] = []
    mentions = sorted({m.group(1).lower() for m in _ELIGIBILITY.finditer(job.description_text)})
    if mentions:
        if not candidate.work_authorization and candidate.requires_sponsorship is None:
            concerns.append(
                f"The job mentions {', '.join(mentions[:3])}. Your profile does not state your work authorization, "
                "so eligibility cannot be checked."
            )
        elif candidate.requires_sponsorship and _NO_SPONSORSHIP.search(job.description_text):
            concerns.append("The job says it cannot sponsor visas, and your profile says you need sponsorship.")

    if concerns:
        category = "eligibility_unclear"
    elif score >= 80:
        category = "strong"
    elif score >= 65:
        category = "good"
    elif score >= 45:
        category = "partial"
    else:
        category = "poor"

    reasons_for: list[str] = []
    reasons_against: list[str] = []
    if matched_required:
        reasons_for.append(
            f"You have {len(matched_required)} of the required skills: {', '.join(matched_required[:6])}."
        )
    if experience["fit"] == "meets":
        reasons_for.append(str(experience["detail"]))
    if relevant:
        reasons_for.append(f"{len(relevant)} of your verified projects use skills from this job.")
    if location_fit:
        reasons_for.append(loc_detail)
    if matched_preferred:
        reasons_for.append(f"You also have nice-to-have skills: {', '.join(matched_preferred[:5])}.")
    if missing_required:
        reasons_against.append(f"Missing required skills: {', '.join(missing_required[:6])}.")
    if experience["fit"] == "below":
        reasons_against.append(str(experience["detail"]))
    if location_fit is False:
        reasons_against.append(loc_detail)
    reasons_against.extend(concerns)
    if place and place.status == preferences.NOT_STATED:
        reasons_against.append(place.detail)
    if missing_preferred:
        reasons_against.append(f"Missing nice-to-have skills: {', '.join(missing_preferred[:5])}.")

    for check in checks:
        if check.preference in (*preferences.LOCATION_PREFERENCES, "experience_levels", "min_salary"):
            continue
        if check.preference in ("excluded_companies", "posting_freshness_days") and check.status == preferences.MATCH:
            continue
        if check.status == preferences.MATCH:
            reasons_for.append(check.detail)
        elif check.status == preferences.MISMATCH and check.preference != "target_companies":
            reasons_against.append(check.detail)
    uncertainty = preferences.eligibility_uncertainty(candidate, mentions)
    wanted_covered, wanted_absent = preferences.wanted_coverage(job, candidate)

    desc_len = len(_DEMO_NOTICE.sub("", job.description_text).strip())
    if desc_len < 200 or not split.required or len(have) < 3:
        confidence = "low"
    elif desc_len >= 600 and len(split.required) >= 3 and len(have) >= 5:
        confidence = "high"
    else:
        confidence = "medium"

    explanation = f"Fit estimate {score}/100 ({category.replace('_', ' ')}). "
    if split.required:
        explanation += f"You match {len(matched_required)} of {len(split.required)} required skills"
        explanation += f" ({', '.join(matched_required[:4])})." if matched_required else "."
    if missing_required:
        explanation += f" Missing: {', '.join(missing_required[:4])}."
    explanation += f" {experience['detail']}"
    if concerns:
        explanation += " Eligibility is unclear from your profile."

    def compatibility(key: str, unset: str) -> dict[str, str]:
        found = by_preference.get(key)
        if found:
            return {"status": found.status, "detail": found.detail}
        return {"status": "no_preference", "detail": unset}

    return {
        "job_id": job.id,
        "score": score,
        "category": category,
        "components": components,
        "matched_skills": [*matched_required, *matched_preferred],
        "missing_required_skills": missing_required,
        "missing_preferred_skills": missing_preferred,
        "experience": experience,
        "location": {"fit": location_fit, "detail": loc_detail},
        "salary": salary,
        "eligibility_concerns": concerns,
        "reasons_for": [r[:300] for r in reasons_for[:5]],
        "reasons_against": [r[:300] for r in reasons_against[:5]],
        "confidence": confidence,
        "explanation": explanation[:600],
        "explanation_source": "deterministic",
        "cited_fact_ids": list(cited),
        "profile_version": profile_version,
        "computed_at": computed_at,
        "disclaimer": DISCLAIMER,
        "required_skills_covered": matched_required,
        "preferred_skills_covered": matched_preferred,
        "wanted_skills": {"covered": wanted_covered, "not_mentioned": wanted_absent},
        "employment": compatibility("employment_types", "No employment type preference set."),
        "work_mode": compatibility("work_modes", "No work mode preference set."),
        "project_evidence": [
            {
                "fact_id": p.fact_id,
                "name": p.name,
                "skills": sorted(job_skills & {canonical_skill(s) for s in p.skills}),
            }
            for p in relevant[:4]
        ],
        "eligibility_uncertainty": uncertainty,
        "preferences": [c.to_dict() for c in checks],
        "preference_bonus": preference_bonus,
    }


# QA for LLM-written explanations ---------------------------------------------------------------

_YEARS_CLAIM = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE)
_GAP_WORDS = re.compile(
    r"\b(missing|gap|gaps|lack|lacks|lacking|not|no|without|learn|learning|consider|build|improve|develop|"
    r"absent|asks for|requires|required|requirement|needs?)\b",
    re.IGNORECASE,
)


def unsupported_claims(
    texts: list[str],
    *,
    candidate_skills: set[str],
    candidate_years: float | None,
    allowed_fact_ids: set[str],
    cited_fact_ids: list[str],
    strength_texts: list[str] | None = None,
) -> list[str]:
    """Findings that make an LLM explanation unusable. Empty means it passed.

    - any cited fact ID that is not one of the candidate's verified facts;
    - a skill mentioned as a strength (in ``strength_texts``) that the candidate does not have;
    - a skill the candidate lacks mentioned anywhere without gap wording in the same sentence;
    - a number of years greater than the candidate's verified experience.
    """
    findings: list[str] = []
    have = {canonical_skill(s) for s in candidate_skills}
    bad_ids = [i for i in cited_fact_ids if i not in allowed_fact_ids]
    if bad_ids:
        findings.append(f"cited {len(bad_ids)} fact id(s) that are not verified facts")
    for text in strength_texts or []:
        for skill in _skills_in(text):
            if skill not in have:
                findings.append(f"claims {skill} as a strength, which is not in the verified profile")
    for text in texts:
        for sentence in re.split(r"(?<=[.!?;])\s+", text):
            lacking = [s for s in _skills_in(sentence) if s not in have]
            if lacking and not _GAP_WORDS.search(sentence):
                findings.append(f"mentions {lacking[0]} without describing it as a gap")
            for match in _YEARS_CLAIM.finditer(sentence):
                claimed = int(match.group(1))
                if claimed > (candidate_years or 0) + 0.5 and not _GAP_WORDS.search(sentence):
                    findings.append(f"states {claimed} years, more than the verified experience")
    return list(dict.fromkeys(findings))
