from __future__ import annotations

import pytest

from apps.jobs.dedup import (
    DedupCandidate,
    DuplicateKind,
    canonicalize_url,
    classify_pair,
    description_similarity,
    extract_ats_id,
    normalize_company,
    normalize_title,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("HTTPS://WWW.Example.COM/Jobs/42/", "https://example.com/Jobs/42"),
        ("https://example.com/jobs/42#apply", "https://example.com/jobs/42"),
        (
            "https://example.com/jobs/42?utm_source=x&utm_Campaign=y&gclid=1&fbclid=2&trk=3&ref=4&src=5&source=6",
            "https://example.com/jobs/42",
        ),
        ("https://jobs.lever.co/acme/abc?lever-source=LinkedIn&lever-origin=applied", "https://jobs.lever.co/acme/abc"),
        ("https://boards.greenhouse.io/acme/jobs/1?gh_src=abc", "https://boards.greenhouse.io/acme/jobs/1"),
        ("https://example.com/careers?b=2&gh_jid=7&a=1", "https://example.com/careers?a=1&b=2&gh_jid=7"),
        ("https://example.com:443/jobs", "https://example.com/jobs"),
        ("https://example.com:8443/jobs", "https://example.com:8443/jobs"),
        ("", ""),
        ("not a url", ""),
    ],
)
def test_canonicalize_url(raw: str, expected: str) -> None:
    assert canonicalize_url(raw) == expected


def test_canonicalize_url_is_idempotent() -> None:
    once = canonicalize_url("https://www.example.com/a/?z=1&utm_medium=email&y=2")
    assert canonicalize_url(once) == once


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://boards.greenhouse.io/acme/jobs/4011001", ("greenhouse", "acme", "4011001")),
        ("https://job-boards.greenhouse.io/acme/jobs/4011001?gh_src=x", ("greenhouse", "acme", "4011001")),
        ("https://job-boards.eu.greenhouse.io/acme/jobs/55", ("greenhouse", "acme", "55")),
        ("https://boards.greenhouse.io/embed/job_app?for=acme&token=77", ("greenhouse", "acme", "77")),
        ("https://boards-api.greenhouse.io/v1/boards/acme/jobs/88", ("greenhouse", "acme", "88")),
        ("https://careers.acme.example/open-roles?gh_jid=4011002", ("greenhouse", None, "4011002")),
        (
            "https://jobs.lever.co/acme/11111111-2222-4333-8444-555555555555",
            ("lever", "acme", "11111111-2222-4333-8444-555555555555"),
        ),
        (
            "https://jobs.lever.co/acme/11111111-2222-4333-8444-555555555555/apply",
            ("lever", "acme", "11111111-2222-4333-8444-555555555555"),
        ),
        (
            "https://jobs.ashbyhq.com/acme/AAAAAAAA-BBBB-4CCC-8DDD-EEEEEEEEEEEE/application",
            ("ashby", "acme", "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"),
        ),
    ],
)
def test_extract_ats_id(url: str, expected: tuple[str, str | None, str]) -> None:
    assert extract_ats_id(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://boards.greenhouse.io/acme",
        "https://jobs.lever.co/acme",
        "https://jobs.lever.co/acme/not-a-uuid",
        "https://jobs.ashbyhq.com/acme",
        "https://example.com/jobs/123",
        "https://evil.example/boards.greenhouse.io/acme/jobs/1",
    ],
)
def test_extract_ats_id_rejects_other_urls(url: str) -> None:
    assert extract_ats_id(url) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Acme Inc.", "acme"),
        ("ACME, Inc", "acme"),
        ("Infosys Limited", "infosys"),
        ("Zoho Corporation Pvt. Ltd.", "zoho"),
        ("Example Widgets Private Limited", "example widgets"),
        ("Tata Consultancy Services Ltd", "tata consultancy services"),
        ("Siemens GmbH", "siemens"),
        ("Acme Technologies", "acme technologies"),
        ("Acme Technologies LLC", "acme technologies"),
        ("Barclays PLC", "barclays"),
        ("Johnson & Johnson", "johnson and johnson"),
        ("Inc", "inc"),
    ],
)
def test_normalize_company(raw: str, expected: str) -> None:
    assert normalize_company(raw) == expected


def test_normalize_company_keeps_distinguishing_words() -> None:
    assert normalize_company("Acme Technologies") != normalize_company("Acme Solutions")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Sr. Software Engineer", "senior software engineer"),
        ("Jr Backend Dev", "junior backend developer"),
        ("SDE II", "software development engineer ii"),
        ("SWE (Remote)", "software engineer"),
        ("Backend Eng [Contract]", "backend engineer"),
        ("Data Engineer - Remote", "data engineer"),
        ("C++ Developer", "c++ developer"),
    ],
)
def test_normalize_title(raw: str, expected: str) -> None:
    assert normalize_title(raw) == expected


def test_description_similarity() -> None:
    text = "We build payment systems with Java and Spring Boot for retail customers across India."
    assert description_similarity(text, text) == 1.0
    assert description_similarity(text, "Completely different words about gardening and cooking.") == 0.0
    assert description_similarity("", "") == 0.0
    assert 0.5 < description_similarity(text, text + " Apply today.") < 1.0


def _candidate(**overrides: str) -> DedupCandidate:
    values = {
        "source_key": "mock",
        "external_id": "1",
        "url": "https://example.com/jobs/1",
        "company_name": "Acme Inc",
        "title": "Sr. Python Developer",
        "location_text": "Bangalore, India",
        "description_text": "Build Python services with Django and PostgreSQL for our analytics product team. " * 3,
    }
    values.update(overrides)
    return DedupCandidate.build(**values)


def test_exact_by_source_reference() -> None:
    decision = classify_pair(_candidate(url="https://a.example/1"), _candidate(url="https://b.example/2"))
    assert decision.kind == DuplicateKind.EXACT
    assert decision.reasons == ["same_source_reference"]


def test_exact_by_canonical_url() -> None:
    a = _candidate(external_id="1", url="https://www.example.com/jobs/1?utm_source=x")
    b = _candidate(source_key="user_url", external_id="z", url="https://example.com/jobs/1/")
    assert classify_pair(a, b).reasons == ["same_canonical_url"]


def test_exact_by_ats_id_across_hosts() -> None:
    a = _candidate(external_id="1", url="https://boards.greenhouse.io/acme/jobs/4011001")
    b = _candidate(source_key="user_url", external_id="2", url="https://acme.example/careers?gh_jid=4011001")
    decision = classify_pair(a, b)
    assert decision.kind == DuplicateKind.EXACT
    assert decision.reasons == ["same_ats_job_id"]


def test_probable_when_same_company_title_location_and_similar_text() -> None:
    a = _candidate(external_id="1", url="https://a.example/1", company_name="ACME Inc.")
    b = _candidate(
        external_id="2",
        url="https://b.example/2",
        company_name="Acme",
        title="Senior Python Developer (Hybrid)",
        location_text="Bengaluru India",
        description_text=a.description_text + " Apply soon.",
    )
    decision = classify_pair(a, b)
    assert decision.kind == DuplicateKind.PROBABLE
    assert decision.score >= 0.8
    assert "same_location" in decision.reasons


def test_probable_across_locations_needs_very_similar_text() -> None:
    a = _candidate(external_id="1", url="https://a.example/1")
    same_text = _candidate(external_id="2", url="https://b.example/2", location_text="Pune")
    assert classify_pair(a, same_text).kind == DuplicateKind.PROBABLE
    assert "very_similar_description" in classify_pair(a, same_text).reasons

    edited = _candidate(
        external_id="3",
        url="https://c.example/3",
        location_text="Pune",
        description_text=a.description_text + " Extra benefits include health insurance and a learning budget.",
    )
    assert classify_pair(a, edited).kind == DuplicateKind.DISTINCT


def test_distinct_when_company_or_title_differ() -> None:
    a = _candidate(external_id="1", url="https://a.example/1")
    assert classify_pair(a, _candidate(external_id="2", url="https://b.example/2", company_name="Other")).kind == (
        DuplicateKind.DISTINCT
    )
    assert classify_pair(a, _candidate(external_id="3", url="https://c.example/3", title="Java Developer")).kind == (
        DuplicateKind.DISTINCT
    )


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("https://example.com/apply?ref=REQ-1001", "https://example.com/apply?ref=REQ-1002"),
        ("https://example.com/apply?jobId=1", "https://example.com/apply?jobId=2"),
        ("https://example.com/careers#/jobs/1", "https://example.com/careers#/jobs/2"),
    ],
)
def test_canonicalize_url_keeps_what_identifies_a_requisition(first: str, second: str) -> None:
    assert canonicalize_url(first) != canonicalize_url(second)
