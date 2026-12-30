from __future__ import annotations

import pytest

from apps.jobs.normalize import (
    MAX_DESCRIPTION_CHARS,
    detect_work_mode,
    extract_skills,
    html_to_text,
    parse_experience,
    parse_salary,
)


def test_html_to_text_removes_scripts_styles_and_tags() -> None:
    markup = (
        "<style>p { color: red }</style><p>Build <b>APIs</b> &amp; services.</p>"
        "<script>document.location='https://evil.example'</script>"
        "<ul><li>Python</li><li>SQL</li></ul><p>Pay&nbsp;is fair &lt;3</p><noscript>enable js</noscript>"
    )
    text = html_to_text(markup)
    assert text == "Build APIs & services.\n\n- Python\n- SQL\n\nPay is fair <3"
    assert "<" not in text.replace("<3", "")
    assert "evil" not in text
    assert "color" not in text
    assert "enable js" not in text


def test_html_to_text_keeps_plain_text_and_line_breaks() -> None:
    assert html_to_text("Line one\nLine two<br>Line three") == "Line one\nLine two\nLine three"
    assert html_to_text("") == ""


def test_html_to_text_caps_length() -> None:
    assert len(html_to_text("a" * (MAX_DESCRIPTION_CHARS + 100))) == MAX_DESCRIPTION_CHARS


@pytest.mark.parametrize(
    ("title", "location", "text", "hint", "expected"),
    [
        ("Backend Engineer", "Pune", "", "hybrid", "hybrid"),
        ("Backend Engineer (Remote)", "", "", None, "remote"),
        ("Backend Engineer", "Remote - India", "", None, "remote"),
        ("Backend Engineer", "Bengaluru (Hybrid)", "", None, "hybrid"),
        ("Backend Engineer", "Chennai - Onsite", "", None, "onsite"),
        ("Backend Engineer", "Pune", "This is a fully remote role.", None, "remote"),
        ("Backend Engineer", "Pune", "We follow a hybrid model.", None, "hybrid"),
        ("Backend Engineer", "Pune", "Our remote offices are lovely.", None, "unknown"),
        ("Backend Engineer", "Not remote - Pune", "", None, "unknown"),
        ("Backend Engineer", "Pune", "", None, "unknown"),
    ],
)
def test_detect_work_mode(title: str, location: str, text: str, hint: str | None, expected: str) -> None:
    assert detect_work_mode(title, location, text, hint=hint) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Requirements:\n0-2 years of experience in Python", (0, 2, "0-2 years of experience in Python")),
        ("We need 3 to 5 yrs of backend work", (3, 5, "We need 3 to 5 yrs of backend work")),
        ("2+ years with Django", (2, None, "2+ years with Django")),
        ("Minimum 4 years exp in Java", (4, None, "Minimum 4 years exp in Java")),
        (
            "At least 6 years of relevant industry experience",
            (6, None, "At least 6 years of relevant industry experience"),
        ),
        ("Freshers are welcome to apply", (0, None, "Freshers are welcome to apply")),
        ("This is an entry-level role", (0, None, "This is an entry-level role")),
        ("A six-month internship", (None, None, None)),
        ("Our company is 25 years old", (None, None, None)),
        ("Matching 401k plan", (None, None, None)),
    ],
)
def test_parse_experience(text: str, expected: tuple[int | None, int | None, str | None]) -> None:
    assert parse_experience(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CTC: ₹12 - 18 LPA", (1_200_000, 1_800_000, "INR", "year")),
        ("Stipend ₹40,000 per month", (40_000, 40_000, "INR", "month")),
        ("INR 8,00,000 - 12,00,000 per annum", (800_000, 1_200_000, "INR", "year")),
        ("8 to 12 lakhs per annum", (800_000, 1_200_000, "INR", "year")),
        ("Salary: $120k-$150k annually", (120_000, 150_000, "USD", "year")),
        ("USD 90,000 - 120,000 per year", (90_000, 120_000, "USD", "year")),
        ("$45/hour", (45, 45, "USD", "hour")),
        ("INR 25,00,000 - 35,00,000", (2_500_000, 3_500_000, "INR", None)),
    ],
)
def test_parse_salary_when_stated(text: str, expected: tuple[int, int, str, str | None]) -> None:
    salary = parse_salary(text)
    assert salary is not None
    assert (salary.min, salary.max, salary.currency, salary.period) == expected
    assert salary.text


@pytest.mark.parametrize(
    "text",
    [
        "Competitive salary and benefits",
        "2-5 years of experience",
        "We raised $5 million last year",
        "Salary negotiable based on experience",
        "Join a team of 120 engineers",
        "",
    ],
)
def test_parse_salary_only_when_explicitly_stated(text: str) -> None:
    assert parse_salary(text) is None


def test_extract_skills_uses_the_shared_taxonomy() -> None:
    skills = extract_skills("We use Java, Spring Boot, PostgreSQL and Docker. Go to our office.")
    assert {"Java", "Spring Boot", "PostgreSQL", "Docker"} <= set(skills)
    assert "Go" not in skills  # ambiguous skills are never matched in free text
