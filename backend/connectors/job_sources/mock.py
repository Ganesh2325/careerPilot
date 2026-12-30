"""Demo data: fictional companies and jobs for tests and demos.

Every job here is invented. Company names are fictional, links point at example.com, and the
source is labeled "Demo data" with ``is_mock=True`` everywhere it appears. The registry only
enables this adapter when ``JOB_SOURCES_ENABLE_MOCK`` is true (default: DEBUG; always in tests).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .base import (
    HealthState,
    HealthStatus,
    JobSourceAdapter,
    JobState,
    JobValidation,
    NormalizedJob,
    PermissionStatus,
    SourceMetadata,
    SourceNotFound,
    SourcePage,
    SourceQuery,
    SourceType,
)

METADATA = SourceMetadata(
    key="mock",
    name="Demo data (fictional jobs)",
    source_type=SourceType.MOCK,
    permission_status=PermissionStatus.PERMITTED,
    access_method="Built-in fictional jobs; no network access",
    docs_url=None,
    terms_url=None,
    terms_reviewed_at=None,
    rate_limit_per_minute=600,
    is_mock=True,
)

DEMO_NOTICE = "Demo data: this is a fictional job posting used for testing and demos. The company is not real."

_PYTHON_BODY = (
    "<p>Fabrikam Demo Analytics builds reporting tools for retail teams. You will write Python services "
    "with Django and PostgreSQL, design REST APIs, review code, and work with the data team on ingestion "
    "pipelines. You will own features from design to production and help keep the test suite fast.</p>"
    "<ul><li>Experience: 1-3 years of experience with Python</li><li>Docker and Git</li>"
    "<li>Good communication</li></ul>"
)


@dataclass(frozen=True)
class _DemoJob:
    id: str
    title: str
    company: str
    location: str
    days_ago: int | None
    body: str
    employment_type: str = "Full-time"
    compensation: str | None = None
    work_mode: str | None = None


_JOBS: tuple[_DemoJob, ...] = (
    _DemoJob(
        "demo-001",
        "Java Backend Engineer",
        "Northwind Demo Labs",
        "Bengaluru, India",
        1,
        "<p>Build payment services with Java, Spring Boot, Kafka, and PostgreSQL on AWS.</p>"
        "<ul><li>2+ years of backend experience</li><li>Microservices and REST APIs</li></ul>",
        compensation="₹12 - 18 LPA",
        work_mode="hybrid",
    ),
    _DemoJob(
        "demo-002",
        "Senior Java Backend Engineer",
        "Contoso Demo Systems",
        "Remote - India",
        2,
        "<p>Fully remote role. Design Java and Spring Boot microservices, Redis caching, and Kubernetes "
        "deployments.</p><p>5-8 years of experience required.</p>",
        work_mode="remote",
    ),
    _DemoJob(
        "demo-003",
        "Backend Engineer (Python)",
        "Tailspin Demo Travel",
        "Pune, India",
        6,
        "<p>Work on booking APIs with Python, FastAPI, and MongoDB. Freshers with strong projects are welcome.</p>",
        employment_type="Full-time",
    ),
    _DemoJob(
        "demo-004",
        "Frontend Engineer",
        "Wingtip Demo Toys",
        "Hyderabad, India",
        10,
        "<p>Build storefront features with React, TypeScript, and Next.js. 3-5 years of experience.</p>",
        compensation="₹15 - 22 LPA",
    ),
    _DemoJob("demo-005", "Python Developer", "Fabrikam Demo Analytics", "Pune, India", 4, _PYTHON_BODY),
    # Same role posted again under a different id with one extra line: a probable duplicate of demo-005.
    _DemoJob(
        "demo-006",
        "Python Developer",
        "Fabrikam Demo Analytics",
        "Pune, India",
        3,
        _PYTHON_BODY + "<p>Apply soon.</p>",
    ),
    _DemoJob(
        "demo-007",
        "Data Analyst",
        "Adventure Works Demo",
        "Mumbai, India",
        20,
        "<p>Analyze sales data with SQL, Python, and Tableau. Entry level role.</p>",
        employment_type="Full-time",
    ),
    _DemoJob(
        "demo-008",
        "Machine Learning Engineer",
        "Litware Demo AI",
        "Remote",
        None,  # the demo source does not state a posting date for this job
        "<p>Train and deploy models with PyTorch and scikit-learn. 2-4 years of experience.</p>",
        compensation="USD 90,000 - 120,000 per year",
        work_mode="remote",
    ),
    _DemoJob(
        "demo-009",
        "Software Development Engineer Intern",
        "Northwind Demo Labs",
        "Bengaluru, India",
        0,
        "<p>Six-month internship working with Java and Spring Boot. Fresher.</p>",
        employment_type="Internship",
        compensation="₹40,000 per month",
        work_mode="onsite",
    ),
    _DemoJob(
        "demo-010",
        "DevOps Engineer",
        "Contoso Demo Systems",
        "Chennai, India",
        35,
        "<p>Run Kubernetes, Terraform, and Jenkins pipelines on AWS. 4+ years of experience.</p>",
    ),
)


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


class MockAdapter(JobSourceAdapter):
    def __init__(self, now: Callable[[], datetime] = _utc_now) -> None:
        self._now = now

    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def _build(self, demo: _DemoJob) -> NormalizedJob:
        now = self._now()
        url = f"https://example.com/demo-jobs/{demo.id}"
        return NormalizedJob(
            source_key=METADATA.key,
            external_id=demo.id,
            title=demo.title,
            company_name=demo.company,
            location_text=demo.location,
            description_html_or_text=f"<p>{DEMO_NOTICE}</p>{demo.body}",
            apply_url=url,
            source_url=url,
            posted_at=(now - timedelta(days=demo.days_ago)) if demo.days_ago is not None else None,
            employment_type=demo.employment_type,
            raw_compensation_text=demo.compensation,
            is_remote=True if demo.work_mode == "remote" else None,
            work_mode_hint=demo.work_mode,
            raw={"id": demo.id, "title": demo.title},
        )

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        # Returns every demo job; keyword, location, and freshness filters are applied by the caller.
        return SourcePage([self._build(job) for job in _JOBS])

    def get_job_details(self, external_id: str) -> NormalizedJob:
        for job in _JOBS:
            if job.id == external_id:
                return self._build(job)
        raise SourceNotFound("No such demo job.")

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        known = any(demo.id == job.external_id for demo in _JOBS)
        return JobValidation(JobState.OPEN if known else JobState.CLOSED, "Demo data")

    def health_check(self) -> HealthStatus:
        return HealthStatus(HealthState.OK, "Demo data")
