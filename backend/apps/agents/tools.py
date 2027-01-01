"""Tool registry with permission checks (docs/AGENT_ARCHITECTURE.md section 4).

An agent only reaches data and side effects through ``ToolBox.call``. A task's toolbox holds the
intersection of its agent's permissions and the workflow's scope; calling a tool without every
permission it requires raises ``PermissionDenied`` before the tool runs. No tool submits, sends,
approves, or changes preferences, and none can read another user's rows: every tool reads through
``for_user(toolbox.user)``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any

from django.utils import timezone

from ai.prompts import Prompt
from ai.providers.base import LLMError, LLMResult

from . import llm
from .errors import PermissionDenied

PERMISSIONS: dict[str, str] = {
    "profile.read_verified": "Read verified profile facts (never unverified or rejected ones, never contact details)",
    "preferences.read": "Read the career-search profile and company preferences",
    "jobs.search_source": "Call one permitted job source adapter",
    "jobs.read": "Read the user's job listings",
    "jobs.write": "Store or refresh job listings (needed with jobs.search_source, because searching stores results)",
    "jobs.mark_duplicates": "Read and summarize duplicate records for listings",
    "matches.write": "Store fit estimates (JobMatch rows)",
    "llm.generate": "Call the configured LLM provider and spend from the daily token budget",
    "documents.write_draft": "Create or reuse a draft tailored resume from verified facts (never submitted or sent)",
    "documents.read": "Read the user's draft documents and re-run their quality gates",
    "documents.read_verified": "Read verified facts and application documents to write and check them",
    "applications.read": "Read the user's applications",
    "applications.create_draft": "Create a draft application for one of the user's jobs",
    "applications.update_draft": "Change the resume and cover letter of a draft application",
    "applications.prepare_answers": "Fill standard answers from verified facts and preferences (never confirms)",
    "applications.request_approval": "Put a draft that passes the checks in the user's approval queue",
}
# Everything a search workflow may do (searching plus drafts). No scope adds submit, send, or approve.
WORKFLOW_SCOPE = frozenset(PERMISSIONS)


@dataclass(frozen=True)
class Tool:
    name: str
    requires: frozenset[str]
    description: str
    fn: Callable[..., Any]


TOOLS: dict[str, Tool] = {}


def tool(name: str, *, requires: Iterable[str] | None = None) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def register(fn: Callable[..., Any]) -> Callable[..., Any]:
        perms = frozenset(requires or {name})
        unknown = perms - set(PERMISSIONS)
        if unknown:
            raise ValueError(f"Unknown permissions {sorted(unknown)}")
        TOOLS[name] = Tool(name, perms, (fn.__doc__ or "").strip().splitlines()[0] if fn.__doc__ else "", fn)
        return fn

    return register


class ToolBox:
    def __init__(self, *, user: Any, workflow: Any, granted: Iterable[str]) -> None:
        self.user = user
        self.workflow = workflow
        self.granted = frozenset(granted)
        self.calls: list[str] = []

    def require(self, name: str) -> Tool:
        found = TOOLS.get(name)
        if found is None:
            raise PermissionDenied(f"Unknown tool {name!r}.", code="unknown_tool")
        missing = found.requires - self.granted
        if missing:
            raise PermissionDenied(f"This step is not allowed to use {name} (missing {', '.join(sorted(missing))}).")
        return found

    def call(self, name: str, **kwargs: Any) -> Any:
        found = self.require(name)
        self.calls.append(name)
        return found.fn(self, **kwargs)


# Profile ---------------------------------------------------------------------------------------


def _month_index(value: str | None) -> int | None:
    if not value:
        return None
    try:
        year = int(value[:4])
        month = int(value[5:7]) if len(value) >= 7 else 1
    except ValueError:
        return None
    return year * 12 + (month - 1)


def experience_months(entries: list[dict[str, Any]], today: date | None = None) -> int | None:
    """Months of dated, non-internship experience with overlaps merged. None when nothing is dated."""
    today = today or timezone.now().date()
    now_index = today.year * 12 + today.month - 1
    spans: list[tuple[int, int]] = []
    for entry in entries:
        if entry.get("is_internship"):
            continue
        start = _month_index(entry.get("start"))
        end = now_index if entry.get("is_current") else _month_index(entry.get("end"))
        if start is None or end is None or end < start:
            continue
        spans.append((start, min(end, now_index) + 1))
    if not spans:
        return None
    spans.sort()
    total, cur_start, cur_end = 0, spans[0][0], spans[0][1]
    for start, end in spans[1:]:
        if start <= cur_end:
            cur_end = max(cur_end, end)
        else:
            total += cur_end - cur_start
            cur_start, cur_end = start, end
    return total + (cur_end - cur_start)


@tool("profile.read_verified")
def read_verified_profile(box: ToolBox) -> dict[str, Any]:
    """Verified facts needed for matching. Contact details, links, and summaries are left out."""
    from apps.profiles.models import FactStatus, FactType, VerifiedProfessionalFact
    from apps.profiles.services import get_profile

    profile = get_profile(box.user)
    facts = VerifiedProfessionalFact.objects.for_user(box.user).alive().filter(status=FactStatus.VERIFIED)
    out: dict[str, Any] = {
        "profile_version": profile.current_version,
        "experience_level": profile.experience_level or None,
        "skills": [],
        "experience": [],
        "projects": [],
        "education": [],
        "certifications": [],
        "verified_fact_ids": [],
    }
    for fact in facts:
        p = fact.payload or {}
        fid = str(fact.pk)
        if fact.fact_type == FactType.SKILL:
            out["skills"].append({"fact_id": fid, "name": p.get("name", "")})
        elif fact.fact_type == FactType.EXPERIENCE:
            out["experience"].append(
                {
                    "fact_id": fid,
                    "title": p.get("title") or "",
                    "organization": p.get("organization") or "",
                    "start": p.get("start"),
                    "end": p.get("end"),
                    "is_current": bool(p.get("is_current")),
                    "is_internship": bool(p.get("is_internship")),
                    "bullets": list(p.get("bullets") or [])[:15],
                }
            )
        elif fact.fact_type == FactType.PROJECT:
            out["projects"].append(
                {
                    "fact_id": fid,
                    "name": p.get("name") or "",
                    "technologies": list(p.get("technologies") or []),
                    "bullets": list(p.get("bullets") or [])[:10],
                }
            )
        elif fact.fact_type == FactType.EDUCATION:
            out["education"].append({"fact_id": fid, "degree": p.get("degree") or "", "end": p.get("end")})
        elif fact.fact_type == FactType.CERTIFICATION:
            out["certifications"].append({"fact_id": fid, "name": p.get("name") or ""})
        else:
            continue  # contact details, links, summaries, achievements are not needed for matching
        out["verified_fact_ids"].append(fid)
    months = experience_months(out["experience"])
    if months is None and profile.experience_level == "fresher":
        months = 0
    out["experience_months"] = months
    return out


# Preferences -----------------------------------------------------------------------------------


@tool("preferences.read")
def read_preferences(box: ToolBox, *, search_profile_id: str | None = None) -> dict[str, Any]:
    """The search profile used by this workflow (or the default one) and company preferences."""
    from apps.preferences.models import CareerSearchProfile, CompanyPreference, CompanyPreferenceKind

    profiles = CareerSearchProfile.objects.for_user(box.user)
    profile = profiles.filter(pk=search_profile_id).first() if search_profile_id else None
    if profile is None and not search_profile_id:
        profile = profiles.filter(is_active=True).order_by("-is_default", "name").first()
    companies = CompanyPreference.objects.for_user(box.user)
    if profile is not None:
        companies = companies.filter(search_profile__isnull=True) | companies.filter(search_profile=profile)
    else:
        companies = companies.filter(search_profile__isnull=True)
    data: dict[str, Any] | None = None
    if profile is not None:
        data = {
            "id": str(profile.pk),
            "name": profile.name,
            "target_titles": list(profile.target_titles),
            "alternative_titles": list(profile.alternative_titles),
            "locations": list(profile.locations),
            "work_modes": list(profile.work_modes),
            "employment_types": list(profile.employment_types),
            "experience_levels": list(profile.experience_levels),
            "required_skills": list(profile.required_skills),
            "optional_skills": list(profile.optional_skills),
            "excluded_technologies": list(profile.excluded_technologies),
            "salary_currency": profile.salary_currency or None,
            "min_salary": profile.min_salary,
            "preferred_salary": profile.preferred_salary,
            "countries": list(profile.countries),
            "industries": list(profile.industries),
            "company_categories": list(profile.company_categories),
            "posting_freshness_days": profile.posting_freshness_days,
            "work_authorization": profile.work_authorization,
            "requires_sponsorship": profile.requires_sponsorship,
        }
    return {
        "search_profile": data,
        "excluded_companies": sorted({c.name for c in companies if c.kind == CompanyPreferenceKind.EXCLUDED}),
        "target_companies": sorted({c.name for c in companies if c.kind == CompanyPreferenceKind.TARGET}),
    }


# Jobs ------------------------------------------------------------------------------------------


@tool("jobs.search_source", requires={"jobs.search_source", "jobs.write"})
def search_source(
    box: ToolBox,
    *,
    source_key: str,
    keywords: list[str],
    locations: list[str],
    freshness_days: int | None,
    max_jobs: int | None,
    countries: list[str] | None = None,
) -> dict[str, Any]:
    """Search one permitted source and store the results (service)."""
    from apps.jobs import services

    found = services.search_single_source(
        box.user,
        source_key,
        keywords=keywords,
        locations=locations,
        freshness_days=freshness_days,
        max_jobs=max_jobs,
        countries=countries,
    )
    return {"result": found.result, "updated": found.updated, "listing_ids": found.listing_ids}


def listing_dict(listing: Any, now: Any = None) -> dict[str, Any]:
    from apps.jobs.freshness import assess

    now = now or timezone.now()
    return {
        "id": str(listing.pk),
        "title": listing.title,
        "company_name": listing.company_name,
        "company_key": listing.company_key,
        "location_text": listing.location_text,
        "work_mode": listing.work_mode,
        "employment_type": listing.employment_type,
        "experience_min_years": listing.experience_min_years,
        "experience_max_years": listing.experience_max_years,
        "salary_min": listing.salary_min,
        "salary_max": listing.salary_max,
        "salary_currency": listing.salary_currency,
        "salary_period": listing.salary_period,
        "skills": list(listing.skills or []),
        "description_text": listing.description_text,
        "description_hash": listing.description_hash,
        "apply_url": listing.apply_url,
        "posted_at": listing.posted_at.isoformat() if listing.posted_at else None,
        "freshness_status": assess(listing.posted_at, listing.last_verified_at, now)["status"],
        "status": listing.status,
        "user_state": listing.user_state,
        "primary_source_key": listing.primary_source_key,
    }


@tool("jobs.read")
def read_jobs(box: ToolBox, *, ids: list[str]) -> list[dict[str, Any]]:
    """The user's listings with these ids, in the given order (missing ids are skipped)."""
    from apps.jobs.models import JobListing

    rows = {str(r.pk): r for r in JobListing.objects.for_user(box.user).filter(pk__in=ids)}
    now = timezone.now()
    return [listing_dict(rows[i], now) for i in ids if i in rows]


@tool("jobs.mark_duplicates", requires={"jobs.read", "jobs.mark_duplicates"})
def duplicate_summary(box: ToolBox, *, listing_ids: list[str], since: Any) -> dict[str, Any]:
    """Exact merges and pending probable-duplicate pairs among this run's listings."""
    from apps.jobs.models import DuplicateDecision, JobDeduplicationRecord, JobListing

    ids = set(listing_ids)
    records = JobDeduplicationRecord.objects.for_user(box.user).filter(listing_id__in=ids)
    exact = records.filter(decision=DuplicateDecision.AUTO_MERGED, created_at__gte=since).count()
    pairs = []
    pending = JobDeduplicationRecord.objects.for_user(box.user).filter(
        decision=DuplicateDecision.PENDING, other_listing__isnull=False
    )
    for rec in pending.filter(listing_id__in=ids) | pending.filter(other_listing_id__in=ids):
        pairs.append({"listing_id": str(rec.listing_id), "other_id": str(rec.other_listing_id), "score": rec.score})
    # Of each pending pair inside this run, evaluate only the earlier-discovered listing.
    order = {
        str(pk): when
        for pk, when in JobListing.objects.for_user(box.user)
        .filter(pk__in=ids)
        .values_list("pk", "first_discovered_at")
    }
    suppressed: dict[str, str] = {}
    for pair in pairs:
        a, b = pair["listing_id"], pair["other_id"]
        if a in order and b in order and a not in suppressed and b not in suppressed:
            later, keep = (a, b) if (order[a], a) > (order[b], b) else (b, a)
            suppressed[later] = keep
    return {"exact_merges": exact, "probable_pairs": pairs, "suppressed": suppressed}


# Matches ---------------------------------------------------------------------------------------


@tool("matches.write")
def write_match(
    box: ToolBox, *, listing_id: str, report: dict[str, Any], search_profile_id: str | None, profile_version: int
) -> str:
    """Create or update the fit estimate for (listing, profile version, search profile). Idempotent."""
    from apps.jobs.models import JobListing, JobMatch

    listing = JobListing.objects.for_user(box.user).filter(pk=listing_id).first()
    if listing is None:
        raise PermissionDenied("That job is not available to this workflow.", code="not_found")
    match, _ = JobMatch.objects.update_or_create(
        owner=box.user,
        listing=listing,
        profile_version=profile_version,
        search_profile_id=search_profile_id,
        defaults={
            "score": int(report["score"]),
            "category": report["category"],
            "report": report,
            "explanation_source": report["explanation_source"],
            "workflow": box.workflow,
            "computed_at": timezone.now(),
        },
    )
    return str(match.pk)


# Documents ---------------------------------------------------------------------------


@tool("documents.write_draft", requires={"documents.write_draft", "profile.read_verified", "jobs.read"})
def tailor_resume(box: ToolBox, *, job_id: str, llm_records: list[Any] | None = None) -> dict[str, Any]:
    """Tailor the master resume to one job (or reuse an identical earlier draft). Stores a draft only."""
    from apps.resumes import generation as service

    workflow = box.workflow
    generation, created = service.request_tailoring(
        box.user,
        job_id=job_id,
        workflow=workflow,
        search_profile=getattr(workflow, "search_profile", None),
        inline=True,
        toolbox=box,
        llm_records=llm_records,
    )
    coverage = generation.keyword_coverage or {}
    job = generation.job
    return {
        "job_id": str(job.pk) if job else job_id,
        "title": job.title if job else "",
        "company_name": job.company_name if job else "",
        "generation_id": str(generation.pk),
        "status": generation.status,
        "decision": generation.decision or None,
        "quality_passed": bool((generation.quality or {}).get("passed")) if generation.quality else None,
        "page_count": (generation.layout or {}).get("page_count"),
        "changes_count": generation.changes.filter(reverted=False).count(),
        "gaps": list(coverage.get("gaps") or []),
        "reused": not created,
        "error": generation.error,
    }


@tool("documents.read", requires={"documents.read", "profile.read_verified"})
def review_documents(box: ToolBox, *, generation_ids: list[str]) -> list[dict[str, Any]]:
    """Fresh gate results and unverified fact ids for the user's draft resumes."""
    from apps.resumes import generation as service

    return service.review(box.user, generation_ids)


# LLM -------------------------------------------------------------------------------------------


@tool("llm.generate")
def generate(
    box: ToolBox, *, prompt: Prompt, rendered: str
) -> tuple[LLMResult | None, llm.CallRecord, LLMError | None]:
    """One structured LLM call. No database access, so it is safe in worker threads."""
    return llm.call(llm.get_provider(), prompt, rendered)


@tool("llm.budget", requires={"llm.generate"})
def budget_remaining(box: ToolBox) -> int:
    """Tokens left in the user's daily budget."""
    from .models import AgentSettings

    snapshot = getattr(box.workflow, "settings_snapshot", None) or {}
    budget = snapshot.get("daily_token_budget")
    if budget is None:
        row = AgentSettings.objects.for_user(box.user).first()
        budget = row.daily_token_budget if row else AgentSettings().daily_token_budget
    return max(0, int(budget) - llm.tokens_used_today(box.user))


# Applications ----------------------------------------------------------------------------------
# There is deliberately no tool that approves, submits, sends, or records a submission.


def _holder(box: ToolBox) -> str:
    """Name under which this workflow holds a preparation lease across its steps."""
    return f"agent:{box.workflow.pk if box.workflow else ''}"


def _application_state(application: Any) -> dict[str, Any]:
    quality = application.quality or {}
    return {
        "application_id": str(application.pk),
        "job_id": str(application.job_id) if application.job_id else None,
        "reference": application.reference,
        "title": application.job_title,
        "company_name": application.company_name,
        "status": application.status,
        "readiness": application.readiness,
        "blockers": list(quality.get("blocking_findings") or [])
        or ([application.preparation_error] if application.preparation_error else []),
        "duplicate_warning": application.duplicate_warning or None,
    }


@tool("applications.read")
def read_applications(box: ToolBox, *, ids: list[str]) -> list[dict[str, Any]]:
    """State of the user's applications with these ids, in the given order."""
    from apps.applications.models import JobApplication

    rows = {str(a.pk): a for a in JobApplication.objects.for_user(box.user).filter(pk__in=ids)}
    return [_application_state(rows[i]) for i in ids if i in rows]


@tool("applications.applied", requires={"applications.read"})
def applied_jobs(box: ToolBox, *, job_ids: list[str]) -> list[str]:
    """Which of these jobs the user already applied to (or may have)."""
    from apps.applications.duplicates import applied_job_ids

    return applied_job_ids(box.user, job_ids)


@tool(
    "applications.prepare",
    requires={
        "applications.create_draft",
        "applications.update_draft",
        "applications.prepare_answers",
        "documents.write_draft",
        "profile.read_verified",
        "jobs.read",
    },
)
def prepare_application(
    box: ToolBox,
    *,
    job_id: str,
    criteria: dict[str, Any],
    use_tailoring: bool,
    llm_records: list[Any] | None = None,
) -> dict[str, Any]:
    """Create a draft application and attach a resume and answers. Finished work is not redone."""
    from apps.applications import preparation, services, state
    from apps.core.exceptions import DomainError

    try:
        application, _ = services.create_application(
            box.user, job_id, source=services.AGENT_SOURCE, workflow=box.workflow, criteria=criteria
        )
    except DomainError as exc:
        if exc.error_code in ("already_applied", "job_closed"):
            return {"skipped": str(exc.detail)}
        raise
    if application.status in state.EDITABLE:
        return {**_application_state(application), "reused": True}
    if application.status not in (*state.PREPARABLE, state.PREPARING):
        return {"skipped": f"Application {application.reference} is already {application.status}."}
    if application.status == state.PREPARING and not preparation.is_stale(application):
        return {"skipped": f"Application {application.reference} is already being prepared."}
    application = preparation.begin(box.user, application.pk, source=services.AGENT_SOURCE, holder=_holder(box))
    try:
        preparation.prepare_resume_and_answers(
            application, use_tailoring=use_tailoring, toolbox=box, llm_records=llm_records
        )
    except Exception:
        preparation.fail(application, "The application could not be prepared. Retry the step.")
        raise
    return {**_application_state(application), "reused": False}


@tool(
    "applications.write_cover_letter",
    requires={"applications.update_draft", "documents.read_verified", "jobs.read"},
)
def write_cover_letter(box: ToolBox, *, application_id: str, llm_records: list[Any] | None = None) -> dict[str, Any]:
    """Draft or keep the cover letter of an application that is being prepared."""
    from apps.applications import preparation, services, state

    application = services.get_application(box.user, application_id)
    if application.status == state.PREPARING and preparation.held_by(application, _holder(box)):
        preparation.write_cover_letter(application, toolbox=box, llm_records=llm_records)
    letter = services.latest_letter(application)
    return {
        "application_id": application_id,
        "source": letter.source if letter else None,
        "version": letter.version if letter else None,
        "quality_passed": letter.quality_passed if letter else None,
    }


@tool("applications.check", requires={"applications.request_approval", "documents.read_verified", "jobs.read"})
def check_application(box: ToolBox, *, application_id: str) -> dict[str, Any]:
    """Run the quality checks and queue a passing application for the user's approval."""
    from apps.applications import preparation, services, state

    application = services.get_application(box.user, application_id)
    if application.status == state.PREPARING and not preparation.held_by(application, _holder(box)):
        return _application_state(application)  # another preparation holds it
    return _application_state(preparation.finish(application, source=services.AGENT_SOURCE))
