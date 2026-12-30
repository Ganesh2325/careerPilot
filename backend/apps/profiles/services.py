"""Fact base operations. Every function takes the acting user and only touches that user's rows."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers, status

from apps.audit.services import record
from apps.core.exceptions import DomainError

from .models import (
    ONBOARDING_STEPS,
    CandidateProfile,
    FactOrigin,
    FactStatus,
    ProfileVersion,
    ValueSource,
    VerifiedProfessionalFact,
)
from .payloads import facts_from_extraction, fingerprint, validate_payload

PROFILE_SNAPSHOT_FIELDS = ("headline", "location", "phone", "experience_level", "resume_page_limit")


def get_profile(user: Any) -> CandidateProfile:
    profile, _ = CandidateProfile.objects.get_or_create(owner=user)
    return profile


def get_fact(user: Any, fact_id: Any) -> VerifiedProfessionalFact:
    fact = VerifiedProfessionalFact.objects.for_user(user).alive().filter(pk=fact_id).first()
    if fact is None:
        raise DomainError("not_found", "Fact not found.", status_code=status.HTTP_404_NOT_FOUND)
    return fact


def _payload_or_error(fact_type: str, payload: Any) -> dict[str, Any]:
    try:
        return validate_payload(fact_type, payload)
    except serializers.ValidationError as exc:
        raise DomainError("invalid_payload", "The fact has invalid or missing values.", details=exc.detail) from exc


def snapshot(user: Any, reason: str) -> ProfileVersion:
    """Write a new immutable version of the verified fact base."""
    profile = CandidateProfile.objects.select_for_update().get(pk=get_profile(user).pk)
    facts = VerifiedProfessionalFact.objects.for_user(user).alive().filter(status=FactStatus.VERIFIED)
    profile.current_version += 1
    profile.save(update_fields=["current_version", "updated_at"])
    return ProfileVersion.objects.create(
        owner=user,
        version=profile.current_version,
        reason=reason,
        snapshot={
            "profile": {f: getattr(profile, f) for f in PROFILE_SNAPSHOT_FIELDS},
            "facts": [{"id": str(f.pk), "type": f.fact_type, "payload": f.payload} for f in facts],
        },
    )


@transaction.atomic
def create_fact(user: Any, *, fact_type: str, payload: Any) -> VerifiedProfessionalFact:
    """A fact the user types in is their own statement, so it is verified immediately."""
    clean = _payload_or_error(fact_type, payload)
    try:
        with transaction.atomic():
            fact = VerifiedProfessionalFact.objects.create(
                owner=user,
                fact_type=fact_type,
                payload=clean,
                fingerprint=fingerprint(fact_type, clean),
                origin=FactOrigin.USER_ENTRY,
                status=FactStatus.VERIFIED,
                verified_at=timezone.now(),
            )
    except IntegrityError as exc:
        raise DomainError("duplicate_fact", "This item is already in your profile.", status_code=409) from exc
    snapshot(user, "fact_created")
    record("profile.fact_created", actor=user, target=fact, fact_type=fact_type)
    return fact


@transaction.atomic
def update_fact(user: Any, fact_id: Any, *, payload: Any) -> VerifiedProfessionalFact:
    """Editing a fact is the user stating it, so the edited fact becomes verified."""
    fact = get_fact(user, fact_id)
    clean = _payload_or_error(fact.fact_type, payload)
    fact.payload = clean
    fact.fingerprint = fingerprint(fact.fact_type, clean)
    fact.status = FactStatus.VERIFIED
    fact.verified_at = timezone.now()
    fact.issues = []
    try:
        with transaction.atomic():
            fact.save()
    except IntegrityError as exc:
        raise DomainError("duplicate_fact", "This item is already in your profile.", status_code=409) from exc
    snapshot(user, "fact_updated")
    record("profile.fact_updated", actor=user, target=fact)
    return fact


@transaction.atomic
def delete_fact(user: Any, fact_id: Any) -> None:
    fact = get_fact(user, fact_id)
    was_verified = fact.status == FactStatus.VERIFIED
    fact.soft_delete()
    if was_verified:
        snapshot(user, "fact_deleted")
    record("profile.fact_deleted", actor=user, target=fact)


@transaction.atomic
def review_facts(user: Any, *, verify: list[Any], reject: list[Any]) -> dict[str, Any]:
    """Confirm or reject extracted facts. Facts with invalid values cannot be verified until edited."""
    if set(map(str, verify)) & set(map(str, reject)):
        raise DomainError("conflicting_review", "A fact cannot be both verified and rejected.")
    facts = {
        str(f.pk): f for f in VerifiedProfessionalFact.objects.for_user(user).alive().filter(pk__in=[*verify, *reject])
    }
    missing = [str(i) for i in [*verify, *reject] if str(i) not in facts]
    if missing:
        raise DomainError("not_found", "Some facts were not found.", status_code=404, details={"ids": missing})

    blocked: dict[str, Any] = {}
    now = timezone.now()
    verified_count = rejected_count = 0
    for fact_id in map(str, verify):
        fact = facts[fact_id]
        try:
            fact.payload = validate_payload(fact.fact_type, fact.payload)
        except serializers.ValidationError as exc:
            blocked[fact_id] = exc.detail
            continue
        fact.status, fact.verified_at = FactStatus.VERIFIED, now
        fact.save(update_fields=["payload", "status", "verified_at", "updated_at"])
        verified_count += 1
    for fact_id in map(str, reject):
        fact = facts[fact_id]
        fact.status, fact.verified_at = FactStatus.REJECTED, None
        fact.save(update_fields=["status", "verified_at", "updated_at"])
        rejected_count += 1
    if verified_count or rejected_count:
        snapshot(user, "facts_reviewed")
        record("profile.facts_reviewed", actor=user, verified=verified_count, rejected=rejected_count)
    return {"verified": verified_count, "rejected": rejected_count, "needs_edit": blocked}


@transaction.atomic
def import_extracted_facts(user: Any, *, resume_version: Any, extracted: dict[str, Any]) -> int:
    """Store extraction output as unverified facts.

    - Unreviewed facts from earlier uploads are replaced; verified and rejected facts are kept.
    - A fact identical to an existing one (same fingerprint) is skipped, so a rejected claim
      does not come back when the same resume is uploaded again.
    """
    VerifiedProfessionalFact.objects.for_user(user).alive().filter(
        origin=FactOrigin.RESUME_EXTRACTION, status=FactStatus.UNVERIFIED
    ).exclude(source_resume_version=resume_version).update(deleted_at=timezone.now())

    existing = set(VerifiedProfessionalFact.objects.for_user(user).alive().values_list("fingerprint", flat=True))
    created = 0
    for order, (fact_type, payload, span, issues) in enumerate(facts_from_extraction(extracted)):
        fp = fingerprint(fact_type, payload)
        if fp in existing:
            continue
        existing.add(fp)
        VerifiedProfessionalFact.objects.create(
            owner=user,
            fact_type=fact_type,
            payload=payload,
            fingerprint=fp,
            origin=FactOrigin.RESUME_EXTRACTION,
            status=FactStatus.UNVERIFIED,
            source_resume_version=resume_version,
            source_span=span,
            issues=issues,
            sort_order=order,
        )
        created += 1

    profile = get_profile(user)
    level = extracted.get("experience_level") or {}
    if profile.experience_level_source != ValueSource.USER:
        profile.experience_level = level.get("value") or ""
        profile.experience_level_source = ValueSource.DERIVED if level.get("value") else ""
        profile.experience_level_reason = (level.get("reason") or "")[:255]
        profile.save(update_fields=["experience_level", "experience_level_source", "experience_level_reason"])
    return created


def update_profile(user: Any, data: dict[str, Any]) -> CandidateProfile:
    profile = get_profile(user)
    for field, value in data.items():
        setattr(profile, field, value)
    if "experience_level" in data:
        profile.experience_level_source = ValueSource.USER if data["experience_level"] else ""
        profile.experience_level_reason = "Set by you." if data["experience_level"] else ""
    profile.save()
    record("profile.updated", actor=user, target=profile, fields=sorted(data))
    return profile


def update_onboarding(user: Any, *, step: int | None, completed: bool | None) -> CandidateProfile:
    profile = get_profile(user)
    if step is not None:
        profile.onboarding_step = max(1, min(step, ONBOARDING_STEPS))
    if completed is not None:
        profile.onboarding_completed_at = timezone.now() if completed else None
        if completed:
            profile.onboarding_step = ONBOARDING_STEPS
    profile.save(update_fields=["onboarding_step", "onboarding_completed_at", "updated_at"])
    return profile
