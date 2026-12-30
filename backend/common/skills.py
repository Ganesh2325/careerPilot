"""Skill taxonomy and alias normalization.

Used by resume extraction now and by job matching later, so both sides agree on what
"the same skill" means. Standard library only.

Matching rules:
- In a skills list (one item per entry), any alias matches case-insensitively.
- In free text (experience bullets, job descriptions), skills flagged ``ambiguous``
  ("C", "R", "Go") are never matched, and skills flagged ``common_word`` ("React",
  "Spring", "Express") only match with their canonical capitalization.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache


class SkillCategory(StrEnum):
    PROGRAMMING_LANGUAGE = "programming_language"
    FRAMEWORK = "framework"
    DATABASE = "database"
    CLOUD_DEVOPS = "cloud_devops"
    AI_ML = "ai_ml"
    TOOL = "tool"
    CONCEPT = "concept"
    UNCATEGORIZED = "uncategorized"


@dataclass(frozen=True)
class SkillDefinition:
    name: str
    category: SkillCategory
    aliases: tuple[str, ...] = ()
    ambiguous: bool = False
    common_word: bool = False


_L = SkillCategory.PROGRAMMING_LANGUAGE
_F = SkillCategory.FRAMEWORK
_D = SkillCategory.DATABASE
_C = SkillCategory.CLOUD_DEVOPS
_A = SkillCategory.AI_ML
_T = SkillCategory.TOOL
_K = SkillCategory.CONCEPT

SKILLS: tuple[SkillDefinition, ...] = (
    # Programming languages
    SkillDefinition("Python", _L, ("python3", "py3")),
    SkillDefinition("Java", _L, ("core java", "java 8", "java 11", "java 17", "java 21")),
    SkillDefinition("JavaScript", _L, ("js", "es6", "ecmascript", "javascript (es6+)")),
    SkillDefinition("TypeScript", _L, ("ts",)),
    SkillDefinition("C", _L, ambiguous=True),
    SkillDefinition("C++", _L, ("cpp", "c plus plus")),
    SkillDefinition("C#", _L, ("csharp", "c sharp")),
    SkillDefinition("Go", _L, ("golang",), ambiguous=True),
    SkillDefinition("Rust", _L, common_word=True),
    SkillDefinition("Kotlin", _L),
    SkillDefinition("Swift", _L, common_word=True),
    SkillDefinition("Ruby", _L, common_word=True),
    SkillDefinition("PHP", _L),
    SkillDefinition("Scala", _L),
    SkillDefinition("R", _L, ambiguous=True),
    SkillDefinition("SQL", _L),
    SkillDefinition("Bash", _L, ("shell scripting", "shell", "bash scripting")),
    SkillDefinition("HTML", _L, ("html5",)),
    SkillDefinition("CSS", _L, ("css3",)),
    SkillDefinition("Dart", _L, common_word=True),
    # Frameworks and libraries
    SkillDefinition("Django", _F),
    SkillDefinition("Django REST Framework", _F, ("drf", "django rest", "django-rest-framework")),
    SkillDefinition("Flask", _F, common_word=True),
    SkillDefinition("FastAPI", _F, ("fast api",)),
    SkillDefinition("Spring Boot", _F, ("springboot", "spring-boot")),
    SkillDefinition("Spring", _F, ("spring framework", "spring mvc"), common_word=True),
    SkillDefinition("Hibernate", _F, ("jpa", "spring data jpa")),
    SkillDefinition("React", _F, ("reactjs", "react.js", "react js"), common_word=True),
    SkillDefinition("Next.js", _F, ("nextjs", "next js")),
    SkillDefinition("Angular", _F, ("angularjs", "angular.js")),
    SkillDefinition("Vue.js", _F, ("vue", "vuejs", "vue js")),
    SkillDefinition("Node.js", _F, ("node", "nodejs", "node js")),
    SkillDefinition("Express.js", _F, ("express", "expressjs"), common_word=True),
    SkillDefinition("Tailwind CSS", _F, ("tailwind", "tailwindcss")),
    SkillDefinition("Redux", _F),
    SkillDefinition("Flutter", _F),
    SkillDefinition("React Native", _F),
    SkillDefinition(".NET", _F, ("dotnet", "asp.net", "asp.net core", ".net core")),
    SkillDefinition("Celery", _F),
    SkillDefinition("Pandas", _F, common_word=True),
    SkillDefinition("NumPy", _F, ("numpy",)),
    # Databases and data stores
    SkillDefinition("PostgreSQL", _D, ("postgres", "postgresql", "psql")),
    SkillDefinition("MySQL", _D),
    SkillDefinition("SQLite", _D),
    SkillDefinition("MongoDB", _D, ("mongo",)),
    SkillDefinition("Redis", _D),
    SkillDefinition("Elasticsearch", _D, ("elastic search", "opensearch")),
    SkillDefinition("Oracle Database", _D, ("oracle db", "oracle sql", "pl/sql")),
    SkillDefinition("Microsoft SQL Server", _D, ("sql server", "mssql", "ms sql")),
    SkillDefinition("DynamoDB", _D),
    SkillDefinition("Cassandra", _D),
    SkillDefinition("Firebase", _D),
    SkillDefinition("pgvector", _D),
    # Cloud and DevOps
    SkillDefinition("AWS", _C, ("amazon web services",)),
    SkillDefinition("Google Cloud", _C, ("gcp", "google cloud platform")),
    SkillDefinition("Microsoft Azure", _C, ("azure",)),
    SkillDefinition("Docker", _C),
    SkillDefinition("Kubernetes", _C, ("k8s",)),
    SkillDefinition("Terraform", _C),
    SkillDefinition("CI/CD", _C, ("ci cd", "continuous integration")),
    SkillDefinition("GitHub Actions", _C),
    SkillDefinition("Jenkins", _C),
    SkillDefinition("Linux", _C),
    SkillDefinition("Nginx", _C),
    SkillDefinition("Kafka", _C, ("apache kafka",)),
    SkillDefinition("RabbitMQ", _C),
    # AI and ML
    SkillDefinition("Machine Learning", _A, ("ml",)),
    SkillDefinition("Deep Learning", _A, ("dl",)),
    SkillDefinition("Natural Language Processing", _A, ("nlp",)),
    SkillDefinition("Computer Vision", _A, ("cv",), ambiguous=True),
    SkillDefinition("Large Language Models", _A, ("llm", "llms")),
    SkillDefinition("Generative AI", _A, ("genai", "gen ai")),
    SkillDefinition("Retrieval-Augmented Generation", _A, ("rag",)),
    SkillDefinition("TensorFlow", _A),
    SkillDefinition("PyTorch", _A),
    SkillDefinition("scikit-learn", _A, ("sklearn", "scikit learn")),
    SkillDefinition("LangChain", _A),
    SkillDefinition("LangGraph", _A),
    SkillDefinition("Hugging Face", _A, ("huggingface", "transformers")),
    SkillDefinition("OpenAI API", _A, ("openai",)),
    SkillDefinition("Prompt Engineering", _A),
    # Tools
    SkillDefinition("Git", _T),
    SkillDefinition("GitHub", _T),
    SkillDefinition("Postman", _T),
    SkillDefinition("Jira", _T),
    SkillDefinition("Maven", _T),
    SkillDefinition("Gradle", _T),
    SkillDefinition("Figma", _T),
    SkillDefinition("Playwright", _T),
    SkillDefinition("Selenium", _T),
    SkillDefinition("JUnit", _T),
    SkillDefinition("pytest", _T),
    # Concepts
    SkillDefinition("REST APIs", _K, ("rest", "rest api", "restful apis", "restful api", "restful")),
    SkillDefinition("GraphQL", _K),
    SkillDefinition("Microservices", _K, ("microservice architecture",)),
    SkillDefinition("Data Structures and Algorithms", _K, ("dsa", "data structures", "algorithms")),
    SkillDefinition("Object-Oriented Programming", _K, ("oop", "oops", "object oriented programming")),
    SkillDefinition("System Design", _K),
    SkillDefinition("Unit Testing", _K),
    SkillDefinition("Agile", _K, ("scrum",), common_word=True),
)


def normalize_key(raw: str) -> str:
    """Lowercase, trim, collapse whitespace, drop surrounding punctuation."""
    text = raw.strip().strip("•·*-–—:;,()[]").rstrip(".").strip()
    return re.sub(r"\s+", " ", text).lower()


@lru_cache(maxsize=1)
def _alias_index() -> dict[str, SkillDefinition]:
    index: dict[str, SkillDefinition] = {}
    for skill in SKILLS:
        for key in (skill.name, *skill.aliases):
            normalized = normalize_key(key)
            if normalized in index and index[normalized] is not skill:
                raise ValueError(f"Duplicate skill alias: {key!r}")
            index[normalized] = skill
    return index


def lookup_skill(raw: str) -> SkillDefinition | None:
    """Return the canonical skill for a list item such as ``"ReactJS"``, or None."""
    return _alias_index().get(normalize_key(raw))


@dataclass(frozen=True)
class SkillMention:
    skill: SkillDefinition
    start: int
    end: int
    matched_text: str


# A skill token may contain letters, digits, '+', '#', '.', '/', '-' and spaces between words.
# Boundaries: not preceded by a word char or '+#.', not followed by a word char or '+#'.
_LEFT = r"(?<![A-Za-z0-9+#.])"
_RIGHT = r"(?![A-Za-z0-9+#])"


# Aliases that are ordinary English words. In free text they only match in the exact
# casing given here, or never when the value is None.
_FREE_TEXT_RISKY_ALIASES: dict[str, str | None] = {
    "rest": "REST",
    "restful": "RESTful",
    "node": "Node",
    "express": "Express",
    "shell": None,
    "transformers": None,
    "dl": None,
    "cv": None,
    "ts": None,
    "mongo": "Mongo",
    "vue": "Vue",
    "scrum": "Scrum",
    "algorithms": None,
    "data structures": None,
}


@lru_cache(maxsize=1)
def _free_text_patterns() -> tuple[re.Pattern[str], re.Pattern[str]]:
    insensitive: set[str] = set()
    sensitive: set[str] = set()
    for skill in SKILLS:
        if skill.ambiguous:
            continue
        for key in (skill.name, *skill.aliases):
            normalized = normalize_key(key)
            if normalized in _FREE_TEXT_RISKY_ALIASES:
                exact = _FREE_TEXT_RISKY_ALIASES[normalized]
                if exact:
                    sensitive.add(exact)
            elif skill.common_word and key == skill.name:
                sensitive.add(key)
            else:
                insensitive.add(key)
    # Longest first so "Spring Boot" wins over "Spring" and "Node.js" over "Node".
    ci_alts = sorted((re.escape(k) for k in insensitive), key=len, reverse=True)
    cs_alts = sorted((re.escape(k) for k in sensitive), key=len, reverse=True)
    ci = re.compile(_LEFT + "(" + "|".join(ci_alts) + ")" + _RIGHT, re.IGNORECASE)
    cs = re.compile(_LEFT + "(" + "|".join(cs_alts) + ")" + _RIGHT)
    return ci, cs


def find_skills_in_text(text: str) -> list[SkillMention]:
    """Find unambiguous skill mentions in free text, without overlapping matches."""
    ci, cs = _free_text_patterns()
    candidates: list[SkillMention] = []
    for pattern in (ci, cs):
        for match in pattern.finditer(text):
            skill = lookup_skill(match.group(1))
            if skill is not None:
                candidates.append(SkillMention(skill, match.start(1), match.end(1), match.group(1)))
    # Keep the longest match at each position, then drop overlaps.
    candidates.sort(key=lambda m: (m.start, -(m.end - m.start)))
    result: list[SkillMention] = []
    last_end = -1
    for mention in candidates:
        if mention.start >= last_end:
            result.append(mention)
            last_end = mention.end
    return result


def unique_skill_names(mentions: list[SkillMention]) -> list[str]:
    seen: dict[str, None] = {}
    for mention in mentions:
        seen.setdefault(mention.skill.name, None)
    return list(seen)
