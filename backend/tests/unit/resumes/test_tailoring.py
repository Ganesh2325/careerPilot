"""Tailoring core: master builder, keywords, deterministic operations, decision, rephrase validator, gates.

No Django and no network: facts are plain ``Fact`` values and layout is the real layout engine.
"""

from __future__ import annotations

from typing import Any

import pytest

from apps.resumes.rendering import ResumeDocument, fit
from apps.resumes.tailoring import (
    Fact,
    GateInput,
    JobKeywords,
    apply_changes,
    build_master,
    extract_job_keywords,
    keyword_coverage,
    plan_tailoring,
    run_gates,
    verified_skill_universe,
)
from apps.resumes.tailoring.rephrase import (
    RewriteContext,
    apply_rewrites,
    prompt_data,
    select_bullets,
    validate_rewrite,
)

JOB_DESCRIPTION = (
    "Requirements:\n- Java and Spring Boot\n- PostgreSQL and REST APIs\n- Kafka\n"
    "Nice to have:\n- Docker\n- Kubernetes\n"
)


def fact(fid: str, type_: str, status: str = "verified", order: int = 0, **payload: Any) -> Fact:
    return Fact(id=fid, type=type_, payload=payload, status=status, sort_order=order)


def base_facts() -> list[Fact]:
    return [
        fact("name", "contact_name", value="Aarav Mehta"),
        fact("email", "contact_email", value="aarav@example.com"),
        fact("phone", "contact_phone", value="+91 98765 43210"),
        fact("gh", "link", kind="github", url="https://github.com/aarav"),
        fact("sum", "summary", text="Backend developer who builds reliable APIs."),
        fact("s-py", "skill", name="Python", category="programming_language", order=1),
        fact("s-sql", "skill", name="SQL", category="programming_language", order=2),
        fact("s-java", "skill", name="Java", category="programming_language", order=3),
        fact("s-dj", "skill", name="Django", category="framework", order=4),
        fact("s-sb", "skill", name="Spring Boot", category="framework", order=5),
        fact("s-pg", "skill", name="PostgreSQL", category="database", order=6),
        fact("s-git", "skill", name="Git", category="tool", order=7),
        fact("s-docker", "skill", name="Docker", category="x", order=8),  # unknown category -> taxonomy
        fact(
            "exp-old",
            "experience",
            title="Software Engineer",
            organization="Acme Corp",
            location="Pune",
            start="2022-01",
            end="2023-12",
            bullets=["Maintained internal dashboards.", "Built payment APIs with Java and Spring Boot."],
            order=10,
        ),
        fact(
            "exp-new",
            "experience",
            title="Backend Engineer",
            organization="Globex",
            start="2024-01",
            is_current=True,
            bullets=["Wrote Python scripts for reports.", "Designed REST APIs with PostgreSQL."],
            order=11,
        ),
        fact(
            "intern",
            "experience",
            title="Backend Intern",
            organization="Initech",
            start="2021-01",
            end="2021-06",
            is_internship=True,
            bullets=["Fixed bugs in Django views."],
            order=12,
        ),
        fact(
            "proj-ml",
            "project",
            name="Image Classifier",
            technologies=["Python"],
            bullets=["Trained a small image model."],
            order=20,
        ),
        fact(
            "proj-pay",
            "project",
            name="Payments API",
            technologies=["Java", "Spring Boot", "PostgreSQL"],
            url="https://github.com/aarav/payments",
            bullets=["Built 6 REST endpoints with Spring Boot and PostgreSQL."],
            order=21,
        ),
        fact(
            "edu",
            "education",
            institution="Pune University",
            degree="B.E. Computer Engineering",
            start="2017",
            end="2021",
            grade="8.1",
            order=30,
        ),
        fact("cert", "certification", name="AWS Cloud Practitioner", issuer="Amazon", date="2023-05", order=40),
        fact("ach", "achievement", text="Won the college hackathon.", order=50),
        # Must never appear anywhere:
        fact("s-k8s", "skill", status="unverified", name="Kubernetes", category="cloud_devops"),
        fact("s-go", "skill", status="rejected", name="Golang", category="programming_language"),
        fact(
            "exp-fake",
            "experience",
            status="unverified",
            title="Staff Engineer",
            organization="Megacorp",
            bullets=["Led 40 engineers."],
        ),
    ]


def master_doc(facts: list[Fact] | None = None, **kwargs: Any) -> ResumeDocument:
    return build_master(facts or base_facts(), location="Pune, India", **kwargs).document


def keywords() -> JobKeywords:
    return extract_job_keywords("Java Backend Engineer", JOB_DESCRIPTION, [])


def gate_input(document: ResumeDocument, *, facts: list[Fact] | None = None, limit: int = 2) -> GateInput:
    facts = facts or base_facts()
    master = master_doc(facts)
    kw = keywords()
    verified = {f.id: f for f in facts if f.status == "verified"}
    coverage = keyword_coverage(
        kw, profile_skills=verified_skill_universe(verified.values()), original=master, tailored=document
    )
    return GateInput(
        document=document,
        master=master,
        facts=verified,
        keywords=kw,
        coverage=coverage,
        layout=fit(document, limit),
        page_limit=limit,
        location="Pune, India",
    )


def gate(result: dict[str, Any], key: str) -> dict[str, Any]:
    return next(g for g in result["gates"] if g["key"] == key)


# Master -----------------------------------------------------------------------------------------


def test_master_uses_only_verified_facts_in_order() -> None:
    doc = master_doc()
    text = " ".join(str(doc.to_dict()).split())
    for forbidden in ("Kubernetes", "Golang", "Staff Engineer", "Megacorp", "40 engineers"):
        assert forbidden not in text
    assert [s.key for s in doc.sections] == [
        "skills",
        "experience",
        "internships",
        "projects",
        "education",
        "certifications",
        "achievements",
    ]
    skills = doc.sections[0]
    assert [(i.heading, i.tags) for i in skills.items] == [
        ("Languages", ["Python", "SQL", "Java"]),
        ("Frameworks & Libraries", ["Django", "Spring Boot"]),
        ("Databases", ["PostgreSQL"]),
        ("Cloud & DevOps", ["Docker"]),
        ("Tools", ["Git"]),
    ]
    assert all(i.fact_id is None and not i.bullets for i in skills.items)
    experience = doc.section("experience")
    assert experience is not None
    assert [i.id for i in experience.items] == ["exp-new", "exp-old"]  # newest first
    new = experience.items[0]
    assert (new.heading, new.subheading, new.meta) == ("Backend Engineer", "Globex", "Jan 2024 – Present")
    assert [b.id for b in new.bullets] == ["exp-new:b0", "exp-new:b1"]
    assert all(b.fact_id == "exp-new" for b in new.bullets)
    projects = doc.section("projects")
    assert projects is not None
    pay = projects.items[1]
    assert (pay.subheading, pay.url, pay.tags) == (
        "Java, Spring Boot, PostgreSQL",
        "https://github.com/aarav/payments",
        ["Java", "Spring Boot", "PostgreSQL"],
    )
    edu = doc.section("education")
    assert edu is not None
    assert edu.items[0].subheading == "Pune University | Grade: 8.1"
    assert edu.items[0].meta == "2017 – 2021"
    assert doc.section("certifications").items[0].meta == "May 2023"  # type: ignore[union-attr]
    ach = doc.section("achievements").items[0]  # type: ignore[union-attr]
    assert ach.heading == ""
    assert ach.bullets[0].id == "ach:b0"
    assert doc.contact.to_dict() == {
        "name": "Aarav Mehta",
        "email": "aarav@example.com",
        "phone": "+91 98765 43210",
        "location": "Pune, India",
        "links": [{"kind": "github", "url": "https://github.com/aarav"}],
    }
    assert doc.summary is not None
    assert doc.summary.fact_ids == ["sum"]


def test_master_without_verified_contact_has_empty_contact() -> None:
    facts = [f for f in base_facts() if not f.type.startswith("contact")]
    doc = build_master(facts).document
    assert doc.contact.name is None
    assert doc.contact.email is None


# Keywords ---------------------------------------------------------------------------------------


def test_job_keywords_split_required_and_preferred() -> None:
    kw = keywords()
    assert kw.required == ("Java", "Spring Boot", "PostgreSQL", "REST APIs", "Kafka")
    assert kw.preferred == ("Docker", "Kubernetes")


def test_keyword_coverage_reports_gaps_never_inserted() -> None:
    facts = base_facts()
    doc = master_doc(facts)
    cov = keyword_coverage(keywords(), profile_skills=verified_skill_universe(facts), original=doc, tailored=doc)
    rows = {r["keyword"]: r for r in cov["keywords"]}
    assert rows["Java"] == {
        "keyword": "Java",
        "importance": "required",
        "in_profile": True,
        "in_original": True,
        "in_tailored": True,
    }
    assert rows["Kafka"]["in_profile"] is False
    assert rows["Kafka"]["in_tailored"] is False
    assert rows["Kubernetes"]["in_profile"] is False  # unverified skill does not count
    assert cov["gaps"] == ["Kafka", "Kubernetes"]
    assert cov["required_coverage"] == {"original": 0.8, "tailored": 0.8}
    assert cov["preferred_coverage"] == {"original": 0.5, "tailored": 0.5}
    assert cov["stuffing"]["passed"] is True


# Tailoring operations ---------------------------------------------------------------------------


def test_tailoring_reorders_skills_bullets_and_projects_but_never_experience() -> None:
    built = build_master(base_facts(), location="Pune, India")
    master = built.document
    result = plan_tailoring(master, keywords(), 2, fit, skill_fact_ids=built.skill_fact_ids)
    assert result.decision == "tailored"
    doc = result.document
    assert doc.section("skills").items[0].tags == ["Java", "Python", "SQL"]  # type: ignore[union-attr]
    frameworks = doc.section("skills").items[1]  # type: ignore[union-attr]
    assert frameworks.tags == ["Spring Boot", "Django"]
    experience = doc.section("experience")
    assert [i.id for i in experience.items] == ["exp-new", "exp-old"]  # type: ignore[union-attr]
    old = experience.items[1]  # type: ignore[union-attr]
    assert [b.id for b in old.bullets] == ["exp-old:b1", "exp-old:b0"]  # relevant bullet first
    assert [i.id for i in doc.section("projects").items] == ["proj-pay", "proj-ml"]  # type: ignore[union-attr]
    types = {c.type for c in result.changes}
    assert types == {"skills_reordered", "bullet_reordered", "item_reordered"}
    assert not any(c.type in ("item_removed", "bullet_removed") for c in result.changes)  # it fits 2 pages
    assert all(c.reason and c.source == "deterministic" for c in result.changes)
    skills_change = next(c for c in result.changes if c.target_id == "skills:programming_language")
    assert skills_change.reason == "Listed Java first in Languages because the job asks for it."
    assert skills_change.fact_ids == ["s-java"]
    assert apply_changes(master, result.changes) == doc  # replay gives the same document
    assert master == master_doc()  # the master is not modified
    # Everything in the tailored document exists in the master: nothing is added.
    assert doc.fact_ids() <= master.fact_ids()
    assert sorted(t for _, i in doc.items() for t in i.tags) == sorted(t for _, i in master.items() for t in i.tags)


def test_fresher_projects_move_above_experience_only_for_freshers() -> None:
    facts = [f for f in base_facts() if f.id not in ("exp-old", "exp-new")]
    master = master_doc(facts)
    fresher = plan_tailoring(master, keywords(), 2, fit, is_fresher=True)
    assert [s.key for s in fresher.document.sections][:3] == ["skills", "projects", "internships"]
    moved = next(c for c in fresher.changes if c.type == "section_reordered")
    assert "Moved Projects above Internships" in moved.reason
    experienced = plan_tailoring(master, keywords(), 2, fit, is_fresher=False)
    assert not any(c.type == "section_reordered" for c in experienced.changes)


def test_removals_only_when_over_the_page_limit() -> None:
    facts = base_facts()
    for n in range(12):
        facts.append(
            fact(
                f"extra-{n}",
                "project",
                name=f"Side Project {n}",
                technologies=["Python"],
                bullets=[f"Wrote script number {n} for a hobby.", f"Documented script {n} thoroughly."],
                order=60 + n,
            )
        )
    master = master_doc(facts)
    assert not fit(master, 1).fits
    result = plan_tailoring(master, keywords(), 1, fit)
    assert result.layout.fits
    assert result.layout.page_count == 1
    removed = [c for c in result.changes if c.type in ("item_removed", "bullet_removed")]
    assert removed
    assert all("1-page limit" in c.reason for c in removed)
    doc = result.document
    # Experience and education entries, their first bullets, and the contact block survive.
    assert [i.id for i in doc.section("experience").items] == ["exp-new", "exp-old"]  # type: ignore[union-attr]
    assert all(i.bullets for i in doc.section("experience").items)  # type: ignore[union-attr]
    assert doc.section("education") is not None
    assert doc.contact == master.contact
    removed_ids = {c.target_id for c in removed}
    assert "proj-pay" not in removed_ids  # the relevant project stays
    assert "ach" in removed_ids  # achievements go first
    # Generous limit: nothing removed.
    roomy = plan_tailoring(master, keywords(), 4, fit)
    assert not any(c.type in ("item_removed", "bullet_removed") for c in roomy.changes)


def test_reuse_original_when_master_already_fits_and_leads_with_keywords() -> None:
    """Scenario E: the master already fits the job, so it is reused with no changes."""
    master = master_doc()
    aligned = extract_job_keywords("Python Developer", "Requirements: Python, SQL and Django.", [])
    result = plan_tailoring(master, aligned, 2, fit)
    assert result.decision == "reuse_original"
    assert result.changes == []
    assert result.document == master
    assert "already fits 2 pages" in result.decision_reason


def test_reuse_original_ignores_immaterial_reordering() -> None:
    # Python leads Languages and every first bullet is already relevant; moving SQL ahead of Java is immaterial.
    master = master_doc()
    kw = JobKeywords(required=("Python",), preferred=("SQL",))
    result = plan_tailoring(master, kw, 2, fit)
    assert result.decision == "reuse_original"


# Rephrase validator -----------------------------------------------------------------------------

CTX = RewriteContext(
    heading="Payments API",
    subheading="Java, Spring Boot, PostgreSQL",
    item_skills=frozenset({"Java", "Spring Boot", "PostgreSQL"}),
    verified_skills=frozenset({"Java", "Spring Boot", "PostgreSQL", "Python", "Docker", "REST APIs"}),
)
ORIGINAL = "Built 6 REST endpoints with Spring Boot and PostgreSQL."


@pytest.mark.parametrize(
    ("rewrite", "finding"),
    [
        ("Built 60 REST endpoints with Spring Boot and PostgreSQL.", "adds numbers"),
        ("Built 6 REST endpoints with Spring Boot, PostgreSQL, and 40% faster responses.", "adds numbers"),
        ("Built dozens of REST endpoints with Spring Boot and PostgreSQL.", "adds quantities"),
        ("Built 6 REST endpoints with Spring Boot, PostgreSQL, and Kubernetes.", "Kubernetes"),
        ("Built 6 REST endpoints with Spring Boot, PostgreSQL, and Docker.", "this entry does not mention"),
        ("Built 6 REST endpoints for Google with Spring Boot and PostgreSQL.", "Google"),
        ("I built 6 REST endpoints with Spring Boot and PostgreSQL.", "first person"),
        ("Built 6 REST endpoints with Spring Boot and PostgreSQL for my team.", "first person"),
        ("Led a team that built 6 REST endpoints with Spring Boot and PostgreSQL.", "leadership"),
        (ORIGINAL + " The service handled payments, refunds, payouts, reconciliation and reports.", "1.4 times"),
        ("Built 6 REST endpoints with Spring Boot and PostgreSQL, see https://x.io.", "link"),
        ("Built 6 REST endpoints with Spring Boot and PostgreSQL for $5k.", "currency"),
    ],
)
def test_validator_rejects_unsupported_rewrites(rewrite: str, finding: str) -> None:
    problems = validate_rewrite(ORIGINAL, rewrite, CTX)
    assert any(finding in p for p in problems), problems


def test_validator_accepts_a_benign_rewrite() -> None:
    assert validate_rewrite(ORIGINAL, "Developed 6 REST endpoints using Spring Boot and PostgreSQL.", CTX) == []
    assert validate_rewrite(ORIGINAL, "Built 6 Spring Boot REST endpoints backed by PostgreSQL.", CTX) == []


def test_prompt_data_holds_only_bullets_and_keywords() -> None:
    master = master_doc()
    candidates = select_bullets(master, keywords())
    data = prompt_data(candidates, keywords())
    assert set(data) == {"keywords", "bullets"}
    assert data["keywords"] == ["Java", "Spring Boot", "PostgreSQL", "REST APIs", "Kafka", "Docker", "Kubernetes"]
    assert all(set(b) == {"bullet_id", "text"} for b in data["bullets"])
    assert 0 < len(data["bullets"]) <= 8
    assert "Maintained internal dashboards." not in [b["text"] for b in data["bullets"]]  # no keyword: not sent


def test_apply_rewrites_keeps_originals_for_rejected_ones() -> None:
    master = master_doc()
    candidates = select_bullets(master, keywords())
    output = {
        "rewrites": [
            {"bullet_id": "proj-pay:b0", "text": "Built 6 REST endpoints with Spring Boot, PostgreSQL and Kubernetes."},
            {"bullet_id": "exp-old:b1", "text": "Developed payment APIs using Java and Spring Boot."},
            {"bullet_id": "not-offered:b0", "text": "Anything."},
        ]
    }
    universe = verified_skill_universe(base_facts())
    outcome = apply_rewrites(master, output, candidates, keywords=keywords(), verified_skills=universe)
    assert [c.target_id for c in outcome.changes] == ["exp-old:b1"]
    change = outcome.changes[0]
    assert (change.type, change.source, change.before) == (
        "bullet_rephrased",
        "llm",
        "Built payment APIs with Java and Spring Boot.",
    )
    assert any("Kubernetes" in f and "Kept the original" in f for f in outcome.findings)
    doc = apply_changes(master, outcome.changes)
    hit = doc.find_bullet("exp-old:b1")
    assert hit is not None
    assert hit[2].source == "rephrased"
    assert hit[2].original_text == "Built payment APIs with Java and Spring Boot."
    assert doc.find_bullet("proj-pay:b0")[2].text == "Built 6 REST endpoints with Spring Boot and PostgreSQL."  # type: ignore[index]


# Gates ------------------------------------------------------------------------------------------


def test_all_gates_pass_on_a_tailored_document() -> None:
    result = plan_tailoring(master_doc(), keywords(), 2, fit)
    quality = run_gates(gate_input(result.document))
    assert quality["passed"] is True, quality
    assert [g["key"] for g in quality["gates"]] == [
        "factual_accuracy",
        "skills_authenticity",
        "experience_consistency",
        "date_consistency",
        "keyword_relevance",
        "grammar",
        "ats_readability",
        "page_count",
        "professional_formatting",
    ]
    assert gate(quality, "factual_accuracy")["label"] == "Factual accuracy"
    for key in ("factual_accuracy", "skills_authenticity", "experience_consistency", "date_consistency"):
        assert gate(quality, key) | {"findings": []} == {
            "key": key,
            "label": gate(quality, key)["label"],
            "passed": True,
            "severity": "block",
            "findings": [],
        }
    assert gate(quality, "ats_readability")["passed"] is True
    keyword_gate = gate(quality, "keyword_relevance")
    assert keyword_gate["severity"] == "info"
    assert any("Kafka" in f for f in keyword_gate["findings"])


def test_factual_accuracy_fails_on_changed_or_untraceable_text() -> None:
    doc = master_doc()
    doc.find_bullet("exp-new:b1")[2].text = "Designed REST APIs with PostgreSQL for 2 million users."  # type: ignore[index]
    assert gate(run_gates(gate_input(doc)), "factual_accuracy")["passed"] is False

    doc = master_doc()
    hit = doc.find_bullet("proj-pay:b0")
    assert hit is not None
    hit[2].text, hit[2].source, hit[2].original_text = (
        "Built 60 REST endpoints with Spring Boot and PostgreSQL.",
        "rephrased",
        hit[2].text,
    )
    result = run_gates(gate_input(doc))
    assert gate(result, "factual_accuracy")["passed"] is False  # the stored rewrite is re-validated
    assert result["passed"] is False

    doc = master_doc()
    doc.section("projects").items[0].fact_id = "exp-fake"  # type: ignore[union-attr]  # unverified fact
    assert gate(run_gates(gate_input(doc)), "factual_accuracy")["passed"] is False

    doc = master_doc()
    doc.contact.email = "someone@else.com"
    assert gate(run_gates(gate_input(doc)), "factual_accuracy")["passed"] is False


def test_factual_accuracy_accepts_a_valid_rewrite() -> None:
    doc = master_doc()
    hit = doc.find_bullet("proj-pay:b0")
    assert hit is not None
    hit[2].text, hit[2].source, hit[2].original_text = (
        "Developed 6 REST endpoints using Spring Boot and PostgreSQL.",
        "rephrased",
        hit[2].text,
    )
    assert gate(run_gates(gate_input(doc)), "factual_accuracy")["passed"] is True


def test_skills_authenticity_fails_on_unverified_skill() -> None:
    doc = master_doc()
    doc.section("skills").items[0].tags.append("Kubernetes")  # type: ignore[union-attr]
    result = gate(run_gates(gate_input(doc)), "skills_authenticity")
    assert result["passed"] is False
    assert any("Kubernetes" in f for f in result["findings"])


def test_experience_consistency_fails_on_changed_title_or_missing_entry() -> None:
    doc = master_doc()
    doc.section("experience").items[0].heading = "Senior Backend Engineer"  # type: ignore[union-attr]
    assert gate(run_gates(gate_input(doc)), "experience_consistency")["passed"] is False
    doc = master_doc()
    doc.section("experience").items.pop()  # type: ignore[union-attr]
    assert gate(run_gates(gate_input(doc)), "experience_consistency")["passed"] is False


def test_date_consistency_fails_on_changed_dates_or_order() -> None:
    doc = master_doc()
    doc.section("experience").items[0].meta = "Jan 2020 – Present"  # type: ignore[union-attr]
    assert gate(run_gates(gate_input(doc)), "date_consistency")["passed"] is False
    doc = master_doc()
    doc.section("experience").items.reverse()  # type: ignore[union-attr]
    assert gate(run_gates(gate_input(doc)), "date_consistency")["passed"] is False


def test_keyword_stuffing_warns_then_blocks() -> None:
    facts = base_facts()
    master = master_doc(facts)
    stuffed = master.copy()
    item = stuffed.section("experience").items[0]  # type: ignore[union-attr]
    for n in range(7):
        item.bullets.append(type(item.bullets[0])(f"exp-new:b{9 + n}", "Used Java daily.", "exp-new"))
    result = gate(run_gates(gate_input(stuffed)), "keyword_relevance")
    assert result["passed"] is False
    assert result["severity"] == "block"
    assert any("Java appears" in f for f in result["findings"])


def test_grammar_warns_only() -> None:
    doc = master_doc()
    doc.find_bullet("exp-new:b0")[2].text = "wrote  the the Python scripts (for reports."  # type: ignore[index]
    result = run_gates(gate_input(doc))
    grammar = gate(result, "grammar")
    assert grammar["passed"] is False
    assert grammar["severity"] == "warn"
    assert len(grammar["findings"]) == 4


def test_ats_readability_fails_on_unsupported_characters() -> None:
    facts = [
        f if f.id != "ach" else fact("ach", "achievement", text="Won 一等奖 at the hackathon.") for f in base_facts()
    ]
    doc = master_doc(facts)
    result = gate(run_gates(gate_input(doc, facts=facts)), "ats_readability")
    assert result["passed"] is False
    assert any("replaced with '?'" in f for f in result["findings"])


def test_page_count_blocks_when_over_the_limit() -> None:
    facts = base_facts() + [
        fact(f"x{n}", "project", name=f"P{n}", technologies=["Python"], bullets=["Wrote code."] * 3, order=70 + n)
        for n in range(15)
    ]
    doc = master_doc(facts)
    result = run_gates(gate_input(doc, facts=facts, limit=1))
    page = gate(result, "page_count")
    assert page["passed"] is False
    assert page["severity"] == "block"
    assert result["passed"] is False


def test_professional_formatting_warns_on_mixed_formats() -> None:
    facts = [f for f in base_facts() if f.type != "contact_email"]
    doc = master_doc(facts)
    result = gate(run_gates(gate_input(doc, facts=facts)), "professional_formatting")
    assert result["passed"] is False
    assert result["severity"] == "warn"
    assert any("email" in f for f in result["findings"])
    assert any("month-and-year and year-only" in f for f in result["findings"])  # education uses years only
