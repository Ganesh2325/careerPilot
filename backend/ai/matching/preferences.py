"""How every stored search preference is treated. Pure functions: no database, clock or network.

hard         the job is removed before the shortlist, with a stated reason
soft         affects the score and explanation only
eligibility  only the user can confirm it; never inferred, never filters
expansion    widens the search; never treated as a skill or title the candidate has

A fact the posting does not state is ``not_stated``, never a mismatch.

``verdict`` is the one rule for hard constraints. The discovery prefilter, ranking (through
``evaluate``), application quality checks and approval checks all use it. The clock is passed in as
``today``; nothing here reads it.

Freshness is a calendar age: ``today`` minus the posting date, both as UTC dates. With a window of N
days, an age of N or less matches and N + 1 or more does not. Only the posting date the source states
counts, never when CareerPilot discovered or verified the job.

Salary preferences (minimum and preferred) are annual amounts. A posting is compared only in the same
currency with a yearly period, or a monthly one times 12. Nothing is converted between currencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime

from common.skills import lookup_skill

from .scoring import CandidateInput, JobInput, canonical_skill, location_matches, split_requirements

HARD, SOFT, ELIGIBILITY, EXPANSION = "hard", "soft", "eligibility", "expansion"
MATCH, MISMATCH, NOT_STATED, NEEDS_CONFIRMATION = "match", "mismatch", "not_stated", "needs_confirmation"

CLASSIFICATION: dict[str, str] = {
    "excluded_companies": HARD,
    "excluded_technologies": HARD,
    "employment_types": HARD,
    "work_modes": HARD,  # soft when the request only says to prioritize them
    "locations": HARD,
    "countries": HARD,  # applies when no location is set
    "posting_freshness_days": HARD,
    "min_salary": HARD,
    "required_skills": HARD,  # also expands the search
    "optional_skills": SOFT,
    "target_companies": SOFT,
    "industries": SOFT,
    "company_categories": SOFT,
    "preferred_salary": SOFT,
    "experience_levels": SOFT,
    "work_authorization": ELIGIBILITY,
    "requires_sponsorship": ELIGIBILITY,
    "target_titles": EXPANSION,
    "alternative_titles": EXPANSION,
}

MAX_BONUS = 5
LOCATION_NOT_STATED = "Location not stated by the posting."
LOCATION_PREFERENCES = ("locations", "countries")


@dataclass(frozen=True)
class Check:
    preference: str
    kind: str
    status: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"preference": self.preference, "class": self.kind, "status": self.status, "detail": self.detail[:300]}


@dataclass(frozen=True)
class Verdict:
    reason: str | None  # the first hard mismatch; None when the job passes
    warnings: tuple[str, ...] = ()  # hard location constraints that could not be checked


# Dates and places ------------------------------------------------------------------------------


def calendar_age_days(posted_at: datetime | str, today: date) -> int:
    """Whole UTC calendar days between the posting date and ``today`` (negative if in the future)."""
    posted = datetime.fromisoformat(posted_at) if isinstance(posted_at, str) else posted_at
    if posted.tzinfo is not None:
        posted = posted.astimezone(UTC)
    return (today - posted.date()).days


def location_status(location_text: str, work_mode: str, wanted: tuple[str, ...] | list[str]) -> str:
    """One job against the wanted locations. No location text on a job not known to be remote is
    ``not_stated``."""
    if any(location_matches(location_text, work_mode, w) for w in wanted):
        return MATCH
    return NOT_STATED if not location_text.strip() and work_mode != "remote" else MISMATCH


def _location_check(job: JobInput, wanted: tuple[str, ...]) -> tuple[str, str]:
    status = location_status(job.location_text, job.work_mode, wanted)
    if status == NOT_STATED:
        return status, LOCATION_NOT_STATED
    word = "matches" if status == MATCH else "is outside"
    return status, f"{job.location_text or 'Remote job'} {word} your preferred locations."


# Readers ---------------------------------------------------------------------------------------

_EMPLOYMENT = (
    ("internship", r"intern(ship)?"),
    ("part_time", r"part ?time"),
    ("contract", r"contract(or)?|freelance|temporary"),
    ("apprenticeship", r"apprentice(ship)?"),
    ("full_time", r"full ?time|permanent"),
)


def employment_keys(text: str | None) -> set[str]:
    """Employment types a posting states. Unrecognized wording gives an empty set (not stated)."""
    cleaned = re.sub(r"[_\-]+", " ", (text or "").lower())
    return {key for key, pattern in _EMPLOYMENT if re.search(rf"\b(?:{pattern})\b", cleaned)}


def _mentions(term: str, text: str) -> bool:
    return bool(term.strip()) and bool(
        re.search(rf"(?<![\w+#]){re.escape(term.strip())}(?![\w+#])", text, re.IGNORECASE)
    )


def _named(term: str, skills: set[str], text: str) -> bool:
    """Known skills are compared by canonical name (so "Go" is not the verb); others by whole word."""
    if lookup_skill(term):
        return canonical_skill(term) in skills
    return _mentions(term, text)


_COUNTRY_WORDS: dict[str, tuple[str, ...]] = {
    "india": ("india", "bengaluru", "bangalore", "hyderabad", "pune", "chennai", "mumbai", "delhi", "gurugram",
              "gurgaon", "noida", "kolkata", "ahmedabad", "kochi", "jaipur", "indore", "coimbatore", "chandigarh"),
    "united states": ("united states", "usa", "us", "new york", "san francisco", "seattle"),
    "united kingdom": ("united kingdom", "uk", "london"),
    "germany": ("germany", "berlin", "munich"),
    "canada": ("canada", "toronto", "vancouver"),
    "australia": ("australia", "sydney", "melbourne"),
    "netherlands": ("netherlands", "amsterdam"),
    "ireland": ("ireland", "dublin"),
    "singapore": ("singapore",),
    "united arab emirates": ("united arab emirates", "uae", "dubai"),
}  # fmt: skip
_COUNTRY_ALIASES = {
    "usa": "united states",
    "us": "united states",
    "uk": "united kingdom",
    "uae": "united arab emirates",
}


def country_search_terms(countries: list[str]) -> list[str]:
    """What a source filter needs to find jobs in these countries: names first, then their cities."""
    if not countries:
        return []
    known = [_COUNTRY_ALIASES.get(c.strip().lower(), c.strip().lower()) for c in countries]
    # Two-letter words are skipped: source filters match substrings. "Remote" is checked again later.
    cities = [w for c in known for w in _COUNTRY_WORDS.get(c, ()) if w != c and len(w) > 2]
    return list(dict.fromkeys([*countries, "Remote", *(w.title() for w in cities)]))


def countries_in(text: str) -> set[str]:
    return {
        country
        for country, words in _COUNTRY_WORDS.items()
        # "us" only counts in capitals, so the pronoun is not a country.
        if any(re.search(r"\bUS\b", text) if w == "us" else _mentions(w, text) for w in words)
    }


def country_status(location_text: str, work_mode: str, wanted: tuple[str, ...] | list[str]) -> tuple[str, str]:
    names = {_COUNTRY_ALIASES.get(w.strip().lower(), w.strip().lower()) for w in wanted}
    place = location_text.strip()
    if not place:
        return NOT_STATED, LOCATION_NOT_STATED
    if any(_mentions(n, place) for n in names):
        return MATCH, f"{place} is in a country you selected."
    if work_mode == "remote" and re.search(r"\b(worldwide|anywhere|global)\b", place, re.IGNORECASE):
        return MATCH, "The job is remote and open to any country."
    found = countries_in(place)
    if not found:
        return NOT_STATED, "Country not stated by the posting."
    if found & names:
        return MATCH, f"{place} is in a country you selected."
    return MISMATCH, f"{place} is outside your selected countries."


_LEVELS = {"fresher": (0, 1), "early_career": (0, 3), "mid_level": (2, 7), "senior": (5, 40)}
_SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|staff|principal|lead|head|director|architect)\b", re.IGNORECASE)


def _level_check(job: JobInput, levels: tuple[str, ...]) -> tuple[str, str]:
    low = job.experience_min_years
    senior = bool(_SENIOR_TITLE.search(job.title))
    if low is None and not senior:
        return NOT_STATED, "Experience level not stated by the posting."
    if senior and (low is None or low >= 3):
        ok = "senior" in levels
    else:
        ok = any(_LEVELS[x][0] <= (low or 0) <= _LEVELS[x][1] for x in levels if x in _LEVELS)
    asked = f"{low}+ years" if low is not None else "a senior title"
    return (MATCH if ok else MISMATCH), f"The posting states {asked}; {'fits' if ok else 'outside'} your levels."


# Salary ------------------------------------------------------------------------------------------

_TO_YEAR = {"year": 1, "month": 12}  # ``wanted`` is annual; hourly pay is not comparable


def _salary_check(job: JobInput, wanted: int, currency: str | None) -> tuple[str, str]:
    if job.salary_min is None and job.salary_max is None:
        return NOT_STATED, "Salary not stated by the posting."
    if not currency or not job.salary_currency:
        return NOT_STATED, "Salary currency not stated, so it cannot be compared."
    if job.salary_currency != currency:
        return NOT_STATED, f"The salary is in {job.salary_currency}, not {currency}; not compared."
    factor = _TO_YEAR.get(job.salary_period or "")
    if factor is None:
        return NOT_STATED, "Salary period not stated or not comparable with an annual figure."
    if job.salary_max is not None:
        ok = job.salary_max * factor >= wanted
        return (MATCH if ok else MISMATCH), (
            f"The stated maximum {'reaches' if ok else 'is below'} {wanted} {currency} a year."
        )
    if (job.salary_min or 0) * factor >= wanted:
        return MATCH, f"The stated salary starts at or above {wanted} {currency} a year."
    return NOT_STATED, "The posting states no maximum salary."


# Evaluation --------------------------------------------------------------------------------------


def evaluate(job: JobInput, candidate: CandidateInput, *, today: date | None = None) -> list[Check]:
    """One check per preference the user set. The prefilter and the match report share this result.

    ``today`` is required when there is a freshness window and the posting states a date."""
    checks: list[Check] = []

    def add(preference: str, status: str, detail: str, kind: str | None = None) -> None:
        checks.append(Check(preference, kind or CLASSIFICATION[preference], status, detail))

    split = split_requirements(job.description_text, job.title, job.skills)
    listed = {canonical_skill(s) for s in job.skills}
    required = set(split.required) | listed
    stated = required | set(split.preferred)
    posting = " ".join((job.title, job.company_name, job.description_text, *job.skills))

    if candidate.excluded_companies:
        excluded = bool(set(job.company_keys) & set(candidate.excluded_companies))
        add(
            "excluded_companies",
            MISMATCH if excluded else MATCH,
            "The company is in your excluded list." if excluded else "The company is not excluded.",
        )

    if candidate.excluded_technologies:
        where = " ".join((job.title, split.required_text, *job.skills))
        hits = [t for t in candidate.excluded_technologies if _named(t, required, where)]
        if hits:
            add("excluded_technologies", MISMATCH, f"Requires technology you excluded: {', '.join(hits[:5])}.")
        elif not required:
            add("excluded_technologies", NOT_STATED, "Required skills not stated by the posting.")
        else:
            add("excluded_technologies", MATCH, "No excluded technology is in the title or required skills.")

    if candidate.wanted_skills:
        covered, absent = wanted_coverage(job, candidate)
        if covered:
            add(
                "required_skills",
                MATCH,
                f"The job involves {len(covered)} of {len(covered) + len(absent)} skills you want.",
            )
        elif stated:
            add("required_skills", MISMATCH, "The job states skills, and none are ones you want it to involve.")
        else:
            add("required_skills", NOT_STATED, "Skills not stated by the posting.")

    if candidate.preferred_employment_types:
        types = employment_keys(job.employment_type)
        if not types:
            add("employment_types", NOT_STATED, "Employment type not stated by the posting.")
        else:
            ok = bool(types & set(candidate.preferred_employment_types))
            add(
                "employment_types",
                MATCH if ok else MISMATCH,
                f"Employment type {job.employment_type} {'matches' if ok else 'is not one you selected'}.",
            )

    if candidate.preferred_work_modes:
        kind = SOFT if candidate.work_modes_are_priority else HARD
        if job.work_mode == "unknown":
            add("work_modes", NOT_STATED, "Work mode not stated by the posting.", kind)
        else:
            ok = job.work_mode in candidate.preferred_work_modes
            add(
                "work_modes",
                MATCH if ok else MISMATCH,
                f"Work mode {job.work_mode} {'matches' if ok else 'is not one you selected'}.",
                kind,
            )

    if candidate.preferred_locations:
        add("locations", *_location_check(job, candidate.preferred_locations))
    elif candidate.countries:
        add("countries", *country_status(job.location_text, job.work_mode, candidate.countries))

    if candidate.freshness_days:
        if job.posted_at is None:
            add("posting_freshness_days", NOT_STATED, "Posting date not stated.")
        elif today is None:
            raise ValueError("today is required to check posting freshness.")
        elif calendar_age_days(job.posted_at, today) > candidate.freshness_days:
            add("posting_freshness_days", MISMATCH, f"Posted more than {candidate.freshness_days} days ago.")
        else:
            add("posting_freshness_days", MATCH, f"Posted on {job.posted_at[:10]}.")

    if candidate.min_salary is not None:
        add("min_salary", *_salary_check(job, candidate.min_salary, candidate.salary_currency))
    if candidate.preferred_salary is not None:
        add("preferred_salary", *_salary_check(job, candidate.preferred_salary, candidate.salary_currency))

    if candidate.preferred_skills:
        hits = [s for s in candidate.preferred_skills if _named(s, stated, posting)]
        add(
            "optional_skills",
            MATCH if hits else (MISMATCH if stated else NOT_STATED),
            f"The job mentions {len(hits)} of your {len(candidate.preferred_skills)} nice-to-have skills.",
        )
    if candidate.target_companies:
        company = " ".join(job.company_name.lower().split())
        ok = company in {" ".join(c.lower().split()) for c in candidate.target_companies}
        add(
            "target_companies",
            MATCH if ok else MISMATCH,
            "The company is on your target list." if ok else "The company is not on your target list.",
        )
    for key, values, label in (
        ("industries", candidate.industries, "industry"),
        ("company_categories", candidate.company_categories, "company category"),
    ):
        if values:
            found = any(_mentions(v, posting) for v in values)
            add(
                key,
                MATCH if found else NOT_STATED,
                f"The posting mentions an {label} you listed." if found else f"The {label} is not stated.",
            )
    if candidate.experience_levels:
        add("experience_levels", *_level_check(job, candidate.experience_levels))
    return checks


def wanted_coverage(job: JobInput, candidate: CandidateInput) -> tuple[list[str], list[str]]:
    """(covered, not mentioned) among the skills the user wants the job to involve. Says nothing about
    what the candidate knows."""
    split = split_requirements(job.description_text, job.title, job.skills)
    stated = set(split.required) | set(split.preferred) | {canonical_skill(s) for s in job.skills}
    text = " ".join((job.title, job.description_text, *job.skills))
    covered = [s for s in candidate.wanted_skills if _named(s, stated, text)]
    return covered, [s for s in candidate.wanted_skills if s not in covered]


def verdict(job: JobInput, candidate: CandidateInput, *, today: date | None = None) -> Verdict:
    """The shared hard-constraint rule. Soft preferences and eligibility questions never affect it."""
    checks = evaluate(job, candidate, today=today)
    return Verdict(
        next((c.detail for c in checks if c.kind == HARD and c.status == MISMATCH), None),
        tuple(c.detail for c in checks if c.preference in LOCATION_PREFERENCES and c.status == NOT_STATED),
    )


def hard_filter_reason(job: JobInput, candidate: CandidateInput, *, today: date | None = None) -> str | None:
    return verdict(job, candidate, today=today).reason


def bonus(checks: list[Check]) -> int:
    """Score points for soft preferences the job satisfies. Nothing is subtracted."""
    points = {"optional_skills": 2, "target_companies": 3, "industries": 1, "company_categories": 1,
              "preferred_salary": 1}  # fmt: skip
    return min(MAX_BONUS, sum(points.get(c.preference, 0) for c in checks if c.status == MATCH))


def eligibility_uncertainty(candidate: CandidateInput, mentions: list[str]) -> list[str]:
    """Open eligibility questions. The user's own answers are repeated back, never interpreted."""
    items: list[str] = []
    if mentions:
        items.append(f"Needs your confirmation: the posting mentions {', '.join(mentions[:3])}.")
    if candidate.requires_sponsorship and "visa sponsorship" not in mentions and "sponsorship" not in mentions:
        items.append(
            "Needs your confirmation: you need sponsorship and the posting does not state whether it is offered."
        )
    if (mentions or candidate.requires_sponsorship) and candidate.work_authorization:
        items.append(f"Needs your confirmation: your stated work authorization is {candidate.work_authorization!r}.")
    return items
