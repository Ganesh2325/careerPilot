"""What each onboarding step requires. The UI asks this module, so the rules live in one place."""

from __future__ import annotations

from typing import Any

from apps.preferences.models import CareerSearchProfile
from apps.resumes.models import ExtractionStatus, ResumeVersion

from .models import FactStatus, FactType, VerifiedProfessionalFact
from .services import get_profile

PREFERENCE_FIELDS = (
    ("target_titles", "Target job titles"),
    ("locations", "Locations"),
    ("work_modes", "Work modes"),
    ("employment_types", "Employment types"),
    ("experience_levels", "Experience levels"),
    ("required_skills", "Required skills"),
)


def missing_by_step(user: Any) -> dict[str, list[str]]:
    """Step id -> what is still missing. An empty list means the step is complete."""
    profile = get_profile(user)
    basics = [
        label
        for label, value in (
            ("Full name", user.full_name),
            ("Headline", profile.headline),
            ("Location", profile.location),
            ("Phone", profile.phone),
            ("Experience level", profile.experience_level),
        )
        if not str(value).strip()
    ]

    latest = (
        ResumeVersion.objects.for_user(user).filter(resume__deleted_at__isnull=True).order_by("-created_at").first()
    )
    resume = [] if latest else ["Upload your resume"]
    extraction = [] if latest and latest.extraction_status == ExtractionStatus.COMPLETED else ["A readable resume"]

    facts = VerifiedProfessionalFact.objects.for_user(user).alive()
    review = []
    waiting = facts.filter(status=FactStatus.UNVERIFIED).count()
    if waiting:
        review.append(f"Verify or reject {waiting} item{'s' if waiting != 1 else ''}")
    if not facts.filter(status=FactStatus.VERIFIED, fact_type=FactType.SKILL).exists():
        review.append("At least one verified skill")

    search = CareerSearchProfile.objects.for_user(user).filter(is_active=True).order_by("-is_default", "name").first()
    preferences = [label for field, label in PREFERENCE_FIELDS if not (search and getattr(search, field))]
    companies = [] if search and search.industries else ["Industries"]

    return {
        "basics": basics,
        "resume": resume,
        "extraction": extraction,
        "review": review,
        "preferences": preferences,
        "companies": companies,
        "sources": [],
        "privacy": [],
        "finish": [],
    }
