"""Rule-based intent parser.

Used when no LLM is configured, when the LLM fails or returns output that fails validation, and by
the mock provider. It only extracts values the message states; anything else stays empty.
"""

from __future__ import annotations

import re

from ai.schemas.contracts import SearchIntent
from common.skills import find_skills_in_text, lookup_skill, unique_skill_names

# Role detection --------------------------------------------------------------------------------

_ROLE_NOUNS = {
    "developer": "Developer",
    "developers": "Developer",
    "engineer": "Engineer",
    "engineers": "Engineer",
    "scientist": "Scientist",
    "scientists": "Scientist",
    "analyst": "Analyst",
    "analysts": "Analyst",
    "architect": "Architect",
    "architects": "Architect",
    "intern": "Intern",
    "interns": "Intern",
    "designer": "Designer",
    "designers": "Designer",
    "programmer": "Programmer",
    "programmers": "Programmer",
    "manager": "Manager",
    "managers": "Manager",
    "sde": "SDE",
    "sdes": "SDE",
}
# Managers are only a role with one of these modifiers ("hiring managers" are people to contact).
_MANAGER_MODIFIERS = {"product", "engineering", "project", "program", "technical"}
_STANDALONE_NOUNS = {"SDE"}
_MODIFIERS = {
    "full": "Full",
    "stack": "Stack",
    "full-stack": "Full Stack",
    "fullstack": "Full Stack",
    "backend": "Backend",
    "back-end": "Backend",
    "frontend": "Frontend",
    "front-end": "Frontend",
    "software": "Software",
    "development": "Development",
    "engineering": "Engineering",
    "data": "Data",
    "ai": "AI",
    "ml": "ML",
    "genai": "GenAI",
    "llm": "LLM",
    "nlp": "NLP",
    "machine": "Machine",
    "learning": "Learning",
    "deep": "Deep",
    "computer": "Computer",
    "vision": "Vision",
    "devops": "DevOps",
    "cloud": "Cloud",
    "platform": "Platform",
    "site": "Site",
    "reliability": "Reliability",
    "sre": "SRE",
    "mobile": "Mobile",
    "android": "Android",
    "ios": "iOS",
    "web": "Web",
    "qa": "QA",
    "test": "Test",
    "automation": "Automation",
    "security": "Security",
    "embedded": "Embedded",
    "systems": "Systems",
    "product": "Product",
    "project": "Project",
    "program": "Program",
    "technical": "Technical",
    "ui": "UI",
    "ux": "UX",
    "ui/ux": "UI/UX",
    "graduate": "Graduate",
    "trainee": "Trainee",
    "junior": "Junior",
    "senior": "Senior",
    "lead": "Lead",
    "staff": "Staff",
    "principal": "Principal",
    "associate": "Associate",
    "business": "Business",
    "research": "Research",
    "applied": "Applied",
    "solutions": "Solutions",
    "application": "Application",
    "database": "Database",
    "big": "Big",
    "analytics": "Analytics",
}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9.+#/-]*")

# Close variants searched alongside the requested titles.
_ROLE_SYNONYMS: dict[str, tuple[str, ...]] = {
    "ai engineer": ("Machine Learning Engineer", "ML Engineer", "GenAI Engineer"),
    "ml engineer": ("Machine Learning Engineer", "AI Engineer"),
    "machine learning engineer": ("ML Engineer", "AI Engineer"),
    "full stack developer": ("Full Stack Engineer", "Fullstack Developer"),
    "full stack engineer": ("Full Stack Developer",),
    "sde": ("Software Development Engineer", "Software Engineer"),
    "software developer": ("Software Engineer",),
    "software engineer": ("Software Developer",),
}


def _modifier(word: str) -> str | None:
    lower = word.lower().rstrip(".,;:")
    if lower in _MODIFIERS:
        return _MODIFIERS[lower]
    skill = lookup_skill(lower)
    if skill is None or len(lower) < 2 or (skill.ambiguous and word != skill.name):
        return None
    return skill.name


def _roles(text: str) -> list[str]:
    words = [(m.group(0), m.start()) for m in _WORD.finditer(text)]
    found: list[str] = []
    for i, (word, _) in enumerate(words):
        noun = _ROLE_NOUNS.get(word.lower().rstrip(".,;:"))
        if noun is None:
            continue
        mods: list[str] = []
        j = i - 1
        while j >= 0 and len(mods) < 4:
            mod = _modifier(words[j][0])
            if mod is None:
                break
            mods.insert(0, mod)
            j -= 1
        if noun == "Manager" and not (mods and mods[-1].lower() in _MANAGER_MODIFIERS):
            continue
        if not mods and noun not in _STANDALONE_NOUNS:
            continue
        title = " ".join([*mods, noun]).replace("Full Stack Stack", "Full Stack")
        found.append(title)
    return found


def _alternatives(roles: list[str]) -> list[str]:
    alts: list[str] = []
    for role in roles:
        lower = role.lower()
        alts.extend(_ROLE_SYNONYMS.get(lower, ()))
        if lower.endswith(" developer"):
            alts.append(role[: -len("developer")] + "Engineer")
        elif lower.endswith(" engineer") and lower not in _ROLE_SYNONYMS:
            alts.append(role[: -len("engineer")] + "Developer")
    wanted = {r.lower() for r in roles}
    return [a for a in dict.fromkeys(alts) if a.lower() not in wanted]


# Locations -------------------------------------------------------------------------------------

_CITIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Bengaluru", ("bengaluru", "bangalore", "blr")),
    ("Hyderabad", ("hyderabad",)),
    ("Pune", ("pune",)),
    ("Chennai", ("chennai", "madras")),
    ("Mumbai", ("mumbai", "bombay", "navi mumbai")),
    ("Delhi NCR", ("delhi ncr", "delhi-ncr", "new delhi", "delhi", "ncr")),
    ("Gurugram", ("gurugram", "gurgaon")),
    ("Noida", ("noida",)),
    ("Kolkata", ("kolkata", "calcutta")),
    ("Ahmedabad", ("ahmedabad",)),
    ("Kochi", ("kochi", "cochin")),
    ("Thiruvananthapuram", ("thiruvananthapuram", "trivandrum")),
    ("Coimbatore", ("coimbatore",)),
    ("Jaipur", ("jaipur",)),
    ("Indore", ("indore",)),
    ("Chandigarh", ("chandigarh",)),
    ("Bhubaneswar", ("bhubaneswar",)),
    ("Mysuru", ("mysuru", "mysore")),
    ("Singapore", ("singapore",)),
    ("London", ("london",)),
    ("Berlin", ("berlin",)),
    ("Amsterdam", ("amsterdam",)),
    ("Dublin", ("dublin",)),
    ("Dubai", ("dubai",)),
    ("Toronto", ("toronto",)),
    ("Sydney", ("sydney",)),
    ("New York", ("new york", "nyc")),
    ("San Francisco", ("san francisco", "bay area")),
    ("Seattle", ("seattle",)),
)
_COUNTRIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("India", ("india",)),
    ("United States", ("united states", "usa", "u.s.")),
    ("United Kingdom", ("united kingdom", "uk")),
    ("Germany", ("germany",)),
    ("Canada", ("canada",)),
    ("Australia", ("australia",)),
    ("Netherlands", ("netherlands",)),
    ("United Arab Emirates", ("uae", "united arab emirates")),
)
_REMOTE_IN = re.compile(r"\bremote(?:ly)?[\s,-]+(?:in\s+|within\s+|from\s+)?(india|anywhere)\b", re.IGNORECASE)
_INDIAN_CITY_COUNT = 18
_ALL_INDIA = re.compile(r"\b(?:anywhere|across|all over|throughout)\s+(?:in\s+)?india\b", re.IGNORECASE)
_REMOTE_INDIA_ALT = re.compile(r"\b(?:india|indian)[\s-]+remote\b", re.IGNORECASE)


def _phrase(alias: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", re.IGNORECASE)


def _locations(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    spans: list[tuple[int, int]] = []

    def take(pos: int, end: int, name: str) -> None:
        if any(s <= pos < e for s, e in spans):
            return
        spans.append((pos, end))
        found.append((pos, name))

    for match in _REMOTE_IN.finditer(text):
        name = "Remote (India)" if match.group(1).lower() == "india" else "Remote"
        take(match.start(), match.end(), name)
    for match in _REMOTE_INDIA_ALT.finditer(text):
        take(match.start(), match.end(), "Remote (India)")
    for name, aliases in (*_CITIES, *_COUNTRIES):
        for alias in sorted(aliases, key=len, reverse=True):
            for match in _phrase(alias).finditer(text):
                if alias == "uk" and match.group(0) != "UK":
                    continue
                take(match.start(), match.end(), name)
    result = list(dict.fromkeys(name for _, name in sorted(found)))
    # "Pune, India" means Pune, not all of India, unless the request says "anywhere/across India".
    indian_cities = {name for name, _ in _CITIES[:_INDIAN_CITY_COUNT]}
    if (
        "India" in result
        and (indian_cities & set(result) or "Remote (India)" in result)
        and not _ALL_INDIA.search(text)
    ):
        result.remove("India")
    return result


# Work modes, experience, freshness, counts ----------------------------------------------------

_WORK_MODES = (
    ("remote", re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b", re.IGNORECASE)),
    ("hybrid", re.compile(r"\bhybrid\b", re.IGNORECASE)),
    ("onsite", re.compile(r"\bon-?site\b|\bin[- ]office\b|\bwork from office\b", re.IGNORECASE)),
)
_FRESHER = re.compile(r"\bfreshers?\b|\bentry[- ]level\b|\bnew grad(?:uate)?s?\b|\bgraduates?\b", re.IGNORECASE)
_RANGE = re.compile(r"\b(\d{1,2})\s*(?:-|–|—|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)\b", re.IGNORECASE)
_UP_TO = re.compile(
    r"\b(?:up to|upto|under|less than|at most|max(?:imum)?)\s+(\d{1,2})\s*(?:years?|yrs?)\b", re.IGNORECASE
)
_SENIOR = re.compile(r"\bsenior[- ]level\b|\bsenior (?:roles|positions|jobs)\b", re.IGNORECASE)
_MID = re.compile(r"\bmid[- ]level\b|\bmid[- ]senior\b", re.IGNORECASE)

_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "fourteen": 14,
    "fifteen": 15,
    "twenty": 20,
    "twenty-five": 25,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "hundred": 100,
}
_NUM = r"(\d{1,3}|" + "|".join(sorted(map(re.escape, _NUMBER_WORDS), key=len, reverse=True)) + ")"
_FRESH_DAYS = re.compile(
    rf"\b(?:posted\s+)?(?:within|in|from|over)\s+(?:the\s+)?(?:last|past)\s+{_NUM}\s+days?\b|\b(?:last|past)\s+{_NUM}\s+days?\b",
    re.IGNORECASE,
)
_FRESH_WEEKS = re.compile(rf"\b(?:last|past)\s+{_NUM}\s+weeks?\b", re.IGNORECASE)
_FRESH_WEEK = re.compile(r"\b(?:this|last|past)\s+week\b|\bweek-old\b", re.IGNORECASE)
_FRESH_DAY = re.compile(r"\b(?:last|past)\s+24\s+hours\b|\bposted today\b|\btoday's\b", re.IGNORECASE)
_FRESH_MONTH = re.compile(r"\b(?:this|last|past)\s+month\b", re.IGNORECASE)
_COUNT = re.compile(
    r"\b(?:find|show|get|search for|look for|give me|list|top|fetch|discover)\s+"
    rf"(?:me\s+)?(?:the\s+)?(?:top\s+)?{_NUM}\b",
    re.IGNORECASE,
)
_COUNT_NOUN = re.compile(
    rf"\b{_NUM}\s+(?:\w+\s+){{0,6}}?(?:jobs|roles|opportunities|positions|openings|listings)\b", re.IGNORECASE
)


def _number(token: str) -> int | None:
    token = token.lower()
    if token.isdigit():
        return int(token)
    return _NUMBER_WORDS.get(token)


def _freshness(text: str) -> int | None:
    if m := _FRESH_DAYS.search(text):
        value = _number(m.group(1) or m.group(2))
        return value if value and 1 <= value <= 365 else None
    if m := _FRESH_WEEKS.search(text):
        weeks = _number(m.group(1))
        return min(weeks * 7, 365) if weeks else None
    if _FRESH_DAY.search(text):
        return 1
    if _FRESH_WEEK.search(text):
        return 7
    if _FRESH_MONTH.search(text):
        return 30
    return None


def _target_count(text: str) -> int | None:
    for pattern in (_COUNT, _COUNT_NOUN):
        for match in pattern.finditer(text):
            # "0-2 years" and "last 7 days" are not counts.
            tail = text[match.end(1) : match.end(1) + 12].lower()
            if re.match(r"\s*(?:-|–|to)\s*\d|\s*\+?\s*(?:years?|yrs?|days?|weeks?)\b", tail):
                continue
            value = _number(match.group(1))
            if value and 1 <= value <= 200:
                return value
    return None


def _experience(text: str) -> tuple[list[str], int | None]:
    levels: list[str] = []
    max_years: int | None = None
    if _FRESHER.search(text):
        levels.append("fresher")
    if m := _RANGE.search(text):
        low, high = int(m.group(1)), int(m.group(2))
        if low <= high <= 40:
            max_years = high
            if low == 0:
                levels.append("fresher")
            if high >= 1 and low < 3:
                levels.append("early_career")
            if high > 3 and low < 7:
                levels.append("mid_level")
    elif m := _UP_TO.search(text):
        max_years = int(m.group(1))
        levels.append("early_career" if max_years <= 3 else "mid_level")
    if _MID.search(text):
        levels.append("mid_level")
    if _SENIOR.search(text):
        levels.append("senior")
    return list(dict.fromkeys(levels)), max_years


# Companies, skills, outcomes -------------------------------------------------------------------

_SKIP_APPLIED = re.compile(
    r"\b(?:skip|exclude|avoid|ignore|leave out|omit|remove|don'?t (?:show|include))\b[^.]{0,40}?\b"
    r"(?:already\s+)?(?:applied|applications?)\b|\b(?:haven'?t|have not|not yet|not already)\s+applied\b",
    re.IGNORECASE,
)
_COMPANY_NAME = r"[A-Z][\w&'-]*(?:\.\w+)*(?:\s+[A-Z][\w&'-]*(?:\.\w+)*){0,3}"
_COMPANY_LIST = rf"({_COMPANY_NAME}(?:\s*(?:,|and|or)\s*{_COMPANY_NAME})*)"
_EXCLUDE = re.compile(rf"\b(?:exclude|excluding|except|avoid|not at|skip|no jobs at|other than)\s+{_COMPANY_LIST}")
_INCLUDE = re.compile(
    rf"\b(?:only at|at companies like|companies like|companies such as|such as|target companies)\s+{_COMPANY_LIST}"
)
_NOT_COMPANIES = {"I", "My", "The", "Remote", "India", "Prioritize", "Only", "Skip", "Find", "Search"}

_REQUIRED_CUE = re.compile(r"\b(?:must (?:have|know|use)|required skills?|requires?|mandatory)\b", re.IGNORECASE)

_OUTCOME_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "tailor_resumes",
        re.compile(
            r"\bprepare\b[^.]{0,30}\b(?:most )?suitable (?:resume|cv)s?\b|"
            r"\b(?:tailor(?:ed|s|ing)?|customi[sz](?:e|ed|es|ing)|optimi[sz](?:e|ed|es|ing)|adapt(?:ed|s|ing)?)\b"
            r"[^.]{0,20}\b(?:resume|cv)s?\b|"
            r"\b(?:resume|cv)s?\b[^.]{0,15}\b(?:tailored|customi[sz]ed|optimi[sz]ed)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "prepare_applications",
        re.compile(
            r"\bprepare\b[^.]{0,40}\b(?:resume|cv|application|cover letter)s?\b|\bapplications? ready\b|"
            r"\bready for submission\b|"
            r"\bapply (?:to|for) (?:them|these|the)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "find_contacts",
        re.compile(
            r"\b(?:recruiters?|hiring managers?|talent acquisition|contacts?|referrals?|hr contacts?)\b", re.IGNORECASE
        ),
    ),
    (
        "draft_outreach",
        re.compile(r"\boutreach\b|\b(?:cold|personali[sz]ed) (?:emails?|messages?)\b|\breach out\b", re.IGNORECASE),
    ),
    (
        "interview_prep",
        re.compile(
            r"\binterview(?:s)?\s*(?:prep|preparation|questions)\b|\bprepare (?:me )?for interviews?\b", re.IGNORECASE
        ),
    ),
)

_NOTE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bproduct[- ]based\b", re.IGNORECASE), "Prioritize product-based companies"),
    (re.compile(r"\bstart-?ups?\b", re.IGNORECASE), "Prioritize startups"),
    (re.compile(r"\bMNCs?\b|\bmultinationals?\b"), "Prioritize multinational companies"),
    (re.compile(r"\bservice[- ]based\b", re.IGNORECASE), "Service-based companies mentioned"),
    (re.compile(r"\banaly[sz]e every job\b", re.IGNORECASE), "Evaluate every job found"),
)
_PRIORITIZE = re.compile(r"\b(?:prioriti[sz]e|prefer(?:ably|red)?|ideally)\b", re.IGNORECASE)


def _companies(pattern: re.Pattern[str], text: str) -> list[str]:
    names: list[str] = []
    for match in pattern.finditer(text):
        for part in re.split(r"\s*(?:,|\band\b|\bor\b)\s*", match.group(1)):
            name = part.strip(" .")
            if name and name.split()[0] not in _NOT_COMPANIES and not name.lower().startswith("compan"):
                names.append(name)
    return list(dict.fromkeys(names))


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _skills(text: str) -> tuple[list[str], list[str]]:
    required: list[str] = []
    preferred: list[str] = []
    for sentence in _sentences(text):
        names = unique_skill_names(find_skills_in_text(sentence))
        if not names:
            continue
        if _REQUIRED_CUE.search(sentence):
            required.extend(names)
        else:
            preferred.extend(names)
    required = list(dict.fromkeys(required))
    return required, [s for s in dict.fromkeys(preferred) if s not in required]


def parse_intent(message: str) -> SearchIntent:
    text = " ".join(message.split())
    roles = list(dict.fromkeys(_roles(text)))
    levels, max_years = _experience(text)
    # "remote India" is a location; it does not restrict the work mode of jobs in the other cities.
    mode_text = _REMOTE_INDIA_ALT.sub(" ", _REMOTE_IN.sub(" ", text))
    work_modes = [mode for mode, pattern in _WORK_MODES if pattern.search(mode_text)]
    outcomes = ["discover", "match"] + [name for name, pattern in _OUTCOME_PATTERNS if pattern.search(text)]
    if "find_contacts" in outcomes and "draft_outreach" not in outcomes and re.search(r"\bmessage", text, re.I):
        outcomes.append("draft_outreach")
    notes = [note for pattern, note in _NOTE_PATTERNS if pattern.search(text)]
    if work_modes and any(
        _PRIORITIZE.search(s) and any(p.search(s) for _, p in _WORK_MODES) for s in _sentences(mode_text)
    ):
        notes.append("Prefer " + " or ".join(work_modes) + " positions")
    required, preferred = _skills(text)
    return SearchIntent(
        roles=roles,
        alternative_roles=_alternatives(roles),
        locations=_locations(text),
        work_modes=work_modes,
        experience_levels=levels,
        max_years_experience=max_years,
        freshness_days=_freshness(text),
        target_count=_target_count(text),
        company_include=_companies(_INCLUDE, text),
        company_exclude=_companies(_EXCLUDE, text),
        skip_applied=bool(_SKIP_APPLIED.search(text)),
        required_skills=required,
        preferred_skills=preferred,
        outcomes=outcomes,
        notes=notes,
    ).normalized()
