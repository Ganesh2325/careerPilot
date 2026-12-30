from __future__ import annotations

import pytest

from ai.intent.rules import parse_intent

EXAMPLE_1 = (
    "Find 30 relevant Full Stack Developer and Backend Developer opportunities in India. Prioritize product-based "
    "companies, startups, and companies offering remote or hybrid positions. My preferred technologies are Java, "
    "Spring Boot, Python, Django, React, Next.js, PostgreSQL, and AI integration. Prioritize fresher and 0–2 years "
    "experience positions. Analyze every job, prepare the most suitable resume, and show me the applications ready "
    "for submission."
)
EXAMPLE_2 = (
    "Search for AI Engineer positions in Bengaluru, Hyderabad, Pune, and remote India. Only consider jobs posted "
    "within the last seven days. Skip companies I have already applied to. Find relevant hiring managers or "
    "recruiters and prepare personalized outreach messages."
)


def test_product_spec_example_1() -> None:
    intent = parse_intent(EXAMPLE_1)
    assert intent.roles == ["Full Stack Developer", "Backend Developer"]
    assert "Backend Engineer" in intent.alternative_roles
    assert intent.locations == ["India"]
    assert intent.work_modes == ["remote", "hybrid"]
    assert intent.experience_levels == ["fresher", "early_career"]
    assert intent.max_years_experience == 2
    assert intent.target_count == 30
    assert intent.freshness_days is None
    assert intent.preferred_skills == ["Java", "Spring Boot", "Python", "Django", "React", "Next.js", "PostgreSQL"]
    assert intent.required_skills == []
    # "prepare the most suitable resume" asks for tailoring (Phase 4); applications stay Phase 5.
    assert intent.outcomes == ["discover", "match", "tailor_resumes", "prepare_applications"]
    assert intent.skip_applied is False
    assert "Prioritize product-based companies" in intent.notes
    assert "Prioritize startups" in intent.notes
    assert "Prefer remote or hybrid positions" in intent.notes


def test_product_spec_example_2() -> None:
    intent = parse_intent(EXAMPLE_2)
    assert intent.roles == ["AI Engineer"]
    assert "Machine Learning Engineer" in intent.alternative_roles
    assert intent.locations == ["Bengaluru", "Hyderabad", "Pune", "Remote (India)"]
    assert intent.work_modes == []  # "remote India" is a location, not a restriction on the city jobs
    assert intent.freshness_days == 7
    assert intent.skip_applied is True
    assert intent.target_count is None
    assert intent.outcomes == ["discover", "match", "find_contacts", "draft_outreach"]
    assert "Manager" not in " ".join(intent.roles)  # "hiring managers" are contacts, not a role


@pytest.mark.parametrize(
    ("message", "roles"),
    [
        ("java backend developer roles", ["Java Backend Developer"]),
        ("Looking for SDE roles", ["SDE"]),
        ("Machine Learning Engineers or Data Scientists", ["Machine Learning Engineer", "Data Scientist"]),
        ("Product Manager jobs", ["Product Manager"]),
        ("find me a job", []),
        ("I want to talk to hiring managers", []),
    ],
)
def test_roles(message: str, roles: list[str]) -> None:
    assert parse_intent(message).roles == roles


@pytest.mark.parametrize(
    ("message", "locations"),
    [
        ("Backend Developer in Bangalore or Gurgaon", ["Bengaluru", "Gurugram"]),
        ("Backend Developer in Delhi NCR, Noida, Mumbai", ["Delhi NCR", "Noida", "Mumbai"]),
        ("Backend Developer in Pune, India", ["Pune"]),
        ("Backend Developer in Pune or anywhere in India", ["Pune", "India"]),
        ("Backend Developer remote in India", ["Remote (India)"]),
        ("Backend Developer, remote anywhere", ["Remote"]),
        (
            "Backend Developer in Kolkata, Ahmedabad, Chennai, Hyderabad",
            ["Kolkata", "Ahmedabad", "Chennai", "Hyderabad"],
        ),
        ("Backend Developer in Singapore or London", ["Singapore", "London"]),
    ],
)
def test_locations(message: str, locations: list[str]) -> None:
    assert parse_intent(message).locations == locations


@pytest.mark.parametrize(
    ("message", "days"),
    [
        ("Backend Developer jobs from the last 7 days", 7),
        ("Backend Developer posted this week", 7),
        ("Backend Developer posted in the past 3 days", 3),
        ("Backend Developer posted in the last 2 weeks", 14),
        ("Backend Developer posted in the last 24 hours", 1),
        ("Backend Developer posted this month", 30),
        ("Backend Developer", None),
    ],
)
def test_freshness(message: str, days: int | None) -> None:
    assert parse_intent(message).freshness_days == days


@pytest.mark.parametrize(
    ("message", "count"),
    [
        ("Find twenty Backend Developer jobs", 20),
        ("Show me the top 10 Backend Developer roles", 10),
        ("Backend Developer, 15 openings please", 15),
        ("Backend Developer with 0-2 years experience positions", None),
        ("Backend Developer posted in the last 7 days", None),
        ("Find 999 Backend Developer jobs", None),
    ],
)
def test_target_count(message: str, count: int | None) -> None:
    assert parse_intent(message).target_count == count


def test_experience_company_and_skill_rules() -> None:
    intent = parse_intent(
        "Entry level Python Developer jobs up to 3 years, excluding Infosys and Wipro. Must have Docker and AWS."
    )
    assert intent.experience_levels == ["fresher", "early_career"]
    assert intent.max_years_experience == 3
    assert intent.company_exclude == ["Infosys", "Wipro"]
    assert intent.required_skills == ["Docker", "AWS"]
    include = parse_intent("Backend Developer at companies like Google, Microsoft and Atlassian")
    assert include.company_include == ["Google", "Microsoft", "Atlassian"]


def test_rules_are_deterministic() -> None:
    assert parse_intent(EXAMPLE_1) == parse_intent(EXAMPLE_1)


@pytest.mark.parametrize(
    "message",
    [
        "Find Java jobs in Pune and tailor my resume for each one",
        "Find Python Developer jobs and customize my resume",
        "Find SDE jobs in Bengaluru and optimise my CV for them",
        "Find Backend Developer jobs and prepare the most suitable resume",
    ],
)
def test_tailoring_requests_are_detected(message: str) -> None:
    assert "tailor_resumes" in parse_intent(message).outcomes


def test_applications_imply_tailoring_and_plain_search_does_not() -> None:
    assert parse_intent("Find Backend Developer jobs and prepare applications").outcomes == [
        "discover",
        "match",
        "tailor_resumes",
        "prepare_applications",
    ]
    assert parse_intent("Find Backend Developer jobs in Pune").outcomes == ["discover", "match"]
    assert "prepare_applications" not in parse_intent("Find Java jobs and tailor my resume").outcomes
