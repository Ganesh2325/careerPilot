from __future__ import annotations

import pytest

from common.skills import SKILLS, SkillCategory, find_skills_in_text, lookup_skill, normalize_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ReactJS", "React"),
        ("react.js", "React"),
        ("Postgres", "PostgreSQL"),
        ("springboot", "Spring Boot"),
        ("DRF", "Django REST Framework"),
        ("k8s", "Kubernetes"),
        ("C++", "C++"),
        ("c#", "C#"),
        (".NET", ".NET"),
        ("  Node.js, ", "Node.js"),
        ("golang", "Go"),
    ],
)
def test_lookup_skill_resolves_aliases(raw: str, expected: str) -> None:
    skill = lookup_skill(raw)
    assert skill is not None
    assert skill.name == expected


def test_lookup_skill_returns_none_for_unknown() -> None:
    assert lookup_skill("Kubeflow Pipelines") is None


def test_aliases_are_unique() -> None:
    seen: dict[str, str] = {}
    for skill in SKILLS:
        for key in (skill.name, *skill.aliases):
            normalized = normalize_key(key)
            assert seen.setdefault(normalized, skill.name) == skill.name, normalized


def test_categories() -> None:
    assert lookup_skill("PostgreSQL").category is SkillCategory.DATABASE  # type: ignore[union-attr]
    assert lookup_skill("Django").category is SkillCategory.FRAMEWORK  # type: ignore[union-attr]


def names(text: str) -> list[str]:
    return [m.skill.name for m in find_skills_in_text(text)]


def test_free_text_prefers_longest_match() -> None:
    assert names("APIs in Spring Boot and Node.js") == ["Spring Boot", "Node.js"]


def test_free_text_does_not_match_inside_words() -> None:
    assert names("JavaScript developer") == ["JavaScript"]


def test_free_text_skips_ambiguous_single_letter_and_go() -> None:
    assert names("We go to C level meetings and use R for nothing") == []


def test_free_text_common_words_need_exact_case() -> None:
    assert names("rest of the team will react and express interest") == []
    assert names("Built REST services with Express") == ["REST APIs", "Express.js"]


def test_free_text_symbols() -> None:
    assert names("Wrote C++ and C# services, ASP.NET APIs, CI/CD") == ["C++", "C#", ".NET", "CI/CD"]
