from __future__ import annotations

from apps.agents.agents.common import candidate_skill_names


def test_skills_named_only_in_verified_bullets_count_as_supported() -> None:
    profile = {
        "skills": [{"name": "Java", "fact_id": "s1"}],
        "experience": [{"fact_id": "e1", "bullets": ["Built 6 REST endpoints in Spring Boot."]}],
        "projects": [{"fact_id": "p1", "technologies": ["Django"], "bullets": ["Deployed with Docker."]}],
    }
    assert candidate_skill_names(profile) >= {"Java", "REST APIs", "Spring Boot", "Django", "Docker"}
    assert "Kubernetes" not in candidate_skill_names(profile)
