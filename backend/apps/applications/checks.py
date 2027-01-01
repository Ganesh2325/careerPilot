"""Independent, deterministic quality checks. No model takes part and nothing can override them."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from django.utils import timezone

from ai.matching.preferences import verdict
from apps.agents.agents.common import candidate_from, job_from, utc_date
from apps.agents.tools import ToolBox, listing_dict
from apps.jobs.models import JobListing, ListingStatus, UserState
from apps.resumes import generation as resume_service
from apps.resumes.models import GenerationStatus

from . import duplicates, facts
from .cover_letter import letter_mentions_role_and_company, validate_letter

BLOCK, WARN = "block", "warn"
ANSWER_CHECKS = ("required_answers", "sensitive_confirmed")
# The part of the package each check is about (``quality.checks[].document``).
DOCUMENTS = {
    "resume": "resume",
    "cover_letter": "cover_letter",
    "required_answers": "answers",
    "sensitive_confirmed": "answers",
    "answers_current": "answers",
    "job_open": "job",
    "duplicate": "application",
    "preferences": "job",
}
VERIFY_WINDOW = timedelta(days=7)


def missing_answers(application: Any) -> tuple[list[str], list[str]]:
    """(required questions without a usable answer, sensitive answers waiting for confirmation)."""
    required: list[str] = []
    unconfirmed: list[str] = []
    for question in application.questions.select_related("answer"):
        answer = getattr(question, "answer", None)
        text = answer.text.strip() if answer else ""
        confirmed = bool(answer and answer.confirmed_at)
        if question.field_type == "file":
            continue  # files are attached by the user on the employer's site
        if question.required and not text:
            required.append(question.label)
        elif question.sensitive and not confirmed and (text or question.required):
            unconfirmed.append(question.label)
    return required, unconfirmed


def _resume(application: Any) -> tuple[list[str], list[str]]:
    user = application.owner
    generation = application.resume_generation
    if generation is not None:
        if generation.job_id != application.job_id:
            return ["The attached resume was prepared for a different job."], []
        if generation.status not in (GenerationStatus.COMPLETED, GenerationStatus.BLOCKED):
            return ["The tailored resume has not finished generating."], []
        review = resume_service.review(user, [str(generation.pk)])[0]
        findings = []
        if review["unverified_fact_ids"]:
            findings.append("The resume uses information that is no longer verified in your profile.")
        quality = review["quality"] or {}
        if not quality.get("passed"):
            failed = [g["key"].replace("_", " ") for g in quality.get("gates") or [] if not g["passed"]]
            findings.append(f"The resume fails its quality checks: {', '.join(failed) or 'not checked'}.")
        return findings, []
    version = application.resume_version
    if version is None or version.resume.deleted_at is not None:
        return ["No resume is attached. Prepare the application again."], []
    return [], ["Your uploaded resume is used as it is; it was not checked against your verified facts."]


def _cover_letter(application: Any) -> tuple[list[str], list[str]]:
    letter = application.cover_letters.order_by("-version").first()
    if letter is None:
        return [], ["There is no cover letter."]
    context = facts.letter_context(application.owner, application)
    findings = validate_letter(letter.text, context)
    findings += letter_mentions_role_and_company(letter.text, application.job_title, application.company_name)
    return findings, []


def _answers_current(application: Any) -> list[str]:
    values = facts.standard_values(application.owner)
    verified = {f.id for f in resume_service.verified_facts(application.owner)}
    findings = []
    for question in application.questions.select_related("answer"):
        answer = getattr(question, "answer", None)
        if answer is None or answer.source != facts.VERIFIED:
            continue
        now = values.get(question.key)
        if set(answer.verified_fact_ids) - verified or now is None or now.text != answer.text:
            findings.append(f"'{question.label}' no longer matches your verified profile. Prepare again to refresh it.")
    return findings


def _job(application: Any) -> tuple[list[str], list[str]]:
    job = application.job
    if job is None:
        return ["The job listing no longer exists."], []
    if job.status == ListingStatus.CLOSED:
        return ["The job is closed."], []
    if job.user_state == UserState.REJECTED:
        return ["You rejected this job."], []
    warnings = []
    if job.status == ListingStatus.STALE:
        warnings.append("No source has recently confirmed that this job is open.")
    elif job.last_verified_at is None or job.last_verified_at < timezone.now() - VERIFY_WINDOW:
        warnings.append("This job has not been verified in the last 7 days. Check that it is still open.")
    return [], warnings


def _duplicate(application: Any) -> tuple[list[str], list[str]]:
    found = duplicates.find_conflicts(
        application.owner, duplicates.identity_of_application(application), exclude=application.pk
    )
    if found.already_applied is not None:
        return [f"You already applied to this job ({found.already_applied.reference})."], []
    return [], [found.warning] if found.warning else []


def criteria_from_preferences(user: Any, search_profile_id: Any = None) -> dict[str, Any]:
    """Hard-filter criteria from the saved search profile: the given one, otherwise the active default."""
    profile = facts.search_profile_for(user, search_profile_id)
    box = ToolBox(user=user, workflow=None, granted={"preferences.read"})
    prefs = box.call("preferences.read", search_profile_id=str(profile.pk) if profile else None)
    data = prefs["search_profile"] or {}
    keys = (
        "locations", "work_modes", "countries", "excluded_technologies", "industries", "company_categories",
        "experience_levels", "required_skills", "employment_types", "min_salary", "preferred_salary",
        "salary_currency",
    )  # fmt: skip
    criteria = {k: data.get(k) for k in keys}
    criteria["preferred_skills"] = data.get("optional_skills")
    criteria["freshness_days"] = data.get("posting_freshness_days")
    criteria["target_companies"] = prefs["target_companies"]
    criteria["company_exclude"] = prefs["excluded_companies"]
    return criteria


def explicit_request(intent: dict[str, Any] | None, merged: dict[str, Any] | None) -> dict[str, Any]:
    """The hard-filter values the user's request itself stated. Values it took from saved preferences are
    left out, so that later changes to those preferences apply."""
    intent = intent or {}
    keys = (
        "locations", "work_modes", "experience_levels", "freshness_days", "required_skills",
        "preferred_skills", "company_exclude",
    )  # fmt: skip
    stated = {k: intent[k] for k in keys if intent.get(k)}
    if "work_modes" in stated:
        stated["work_modes_are_priority"] = bool((merged or {}).get("work_modes_are_priority"))
    return stated


def current_criteria(application: Any) -> dict[str, Any]:
    """The latest saved preferences, overlaid with what the creating request stated."""
    workflow = application.workflow
    criteria = criteria_from_preferences(application.owner, workflow.search_profile_id if workflow else None)
    stated = dict((application.criteria_snapshot or {}).get("request") or {})
    excluded = {*(criteria.get("company_exclude") or []), *(stated.pop("company_exclude", None) or [])}
    criteria.update(stated)
    criteria["company_exclude"] = sorted(excluded)
    return criteria


def _preferences(application: Any, now: datetime) -> tuple[list[str], list[str]]:
    job = application.job
    if job is None:
        return [], []
    box = ToolBox(user=application.owner, workflow=None, granted={"profile.read_verified"})
    candidate = candidate_from(box.call("profile.read_verified"), current_criteria(application))
    found = verdict(job_from(listing_dict(job, now)), candidate, today=utc_date(now))
    return ([found.reason] if found.reason else []), list(found.warnings)


def lock_job(application: Any) -> None:
    """Hold the listing until the transaction ends, so it cannot close while an approval is decided.
    Call after locking the application row."""
    if application.job_id is not None:
        rows = JobListing.objects.for_user(application.owner).select_for_update(no_key=True)
        application.job = rows.filter(pk=application.job_id).first()


def job_blockers(application: Any, now: datetime | None = None) -> list[tuple[str, str]]:
    """(reason code, message) for every rule about the job that blocks a future submission. The same
    functions as ``run``; warnings are not included."""
    now = now or timezone.now()
    job = application.job
    code = "job_unavailable" if job is None else "job_closed" if job.status == ListingStatus.CLOSED else "job_rejected"
    return [
        *((code, message) for message in _job(application)[0]),
        *(("duplicate", message) for message in _duplicate(application)[0]),
        *(("preferences", message) for message in _preferences(application, now)[0]),
    ]


def run(application: Any, *, now: datetime | None = None) -> dict[str, Any]:
    """The API ``Quality`` shape."""
    now = now or timezone.now()
    required, unconfirmed = missing_answers(application)
    results: list[tuple[str, str, list[str], list[str]]] = [
        ("resume", "Resume uses verified facts and passes its checks", *_resume(application)),
        ("cover_letter", "Cover letter is factual and matches the job", *_cover_letter(application)),
        ("required_answers", "Required questions are answered", [f"Answer '{x}'." for x in required], []),
        ("sensitive_confirmed", "Sensitive answers are confirmed by you",
         [f"Confirm your answer to '{x}'." for x in unconfirmed], []),
        ("answers_current", "Answers match your current profile", _answers_current(application), []),
        ("job_open", "The job is open", *_job(application)),
        ("duplicate", "Not already applied", *_duplicate(application)),
        ("preferences", "Meets your must-have preferences", *_preferences(application, now)),
    ]  # fmt: skip
    checks = [
        {
            "key": key,
            "document": DOCUMENTS[key],
            "label": label,
            "passed": not blocking,
            "severity": BLOCK if blocking or not warnings else WARN,
            "findings": [*blocking, *warnings],
        }
        for key, label, blocking, warnings in results
    ]
    blocking_findings = [f for _, _, blocking, _ in results for f in blocking]
    return {
        "passed": not blocking_findings,
        "blocking_findings": blocking_findings,
        "warnings": [f for _, _, _, warnings in results for f in warnings],
        "checks": checks,
        "validated_at": now.isoformat(),
    }


def readiness(quality: dict[str, Any]) -> str:
    failed = {c["key"] for c in quality["checks"] if not c["passed"]}
    if not failed:
        return "ready_for_review"
    return "needs_input" if failed <= set(ANSWER_CHECKS) else "blocked"
