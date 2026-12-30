"""Job discovery data. Every row is owned by one user (see docs/database-design.md, Phase 2)."""

from __future__ import annotations

from django.db import models

from apps.core.models import OwnedModel


class WorkMode(models.TextChoices):
    REMOTE = "remote"
    HYBRID = "hybrid"
    ONSITE = "onsite"
    UNKNOWN = "unknown"


class ListingStatus(models.TextChoices):
    ACTIVE = "active"
    STALE = "stale"
    CLOSED = "closed"
    UNKNOWN = "unknown"


class UserState(models.TextChoices):
    DISCOVERED = "discovered"
    SAVED = "saved"
    REJECTED = "rejected"


class SalaryPeriod(models.TextChoices):
    YEAR = "year"
    MONTH = "month"
    HOUR = "hour"


class JobBoardSubscription(OwnedModel):
    """A public ATS board the user wants included in their searches."""

    source_key = models.CharField(max_length=40)
    board_token = models.CharField(max_length=100)
    company_name = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["source_key", "board_token"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "source_key", "board_token"], name="unique_board_subscription")
        ]


class JobListing(OwnedModel):
    """One canonical job for one user. Several source references can point at it (provenance)."""

    title = models.CharField(max_length=300)
    company_name = models.CharField(max_length=200)
    company_key = models.CharField(max_length=200)
    location_text = models.CharField(max_length=300, blank=True)
    work_mode = models.CharField(max_length=10, choices=WorkMode.choices, default=WorkMode.UNKNOWN)
    employment_type = models.CharField(max_length=60, null=True, blank=True)
    experience_min_years = models.PositiveSmallIntegerField(null=True, blank=True)
    experience_max_years = models.PositiveSmallIntegerField(null=True, blank=True)
    experience_text = models.CharField(max_length=200, null=True, blank=True)
    # Salary fields are filled only when the posting states a salary.
    salary_min = models.PositiveBigIntegerField(null=True, blank=True)
    salary_max = models.PositiveBigIntegerField(null=True, blank=True)
    salary_currency = models.CharField(max_length=3, null=True, blank=True)
    salary_period = models.CharField(max_length=5, choices=SalaryPeriod.choices, null=True, blank=True)
    salary_text = models.CharField(max_length=200, null=True, blank=True)
    skills = models.JSONField(default=list, blank=True)
    skills_text = models.TextField(blank=True, editable=False)  # lowercase copy for text search
    description_text = models.TextField(blank=True)  # plain text only; raw HTML is never stored
    description_hash = models.CharField(max_length=64, blank=True)
    apply_url = models.URLField(max_length=2048, blank=True)
    source_url = models.URLField(max_length=2048, blank=True)
    canonical_url = models.CharField(max_length=2048, blank=True, db_index=True)
    ats_job_key = models.CharField(max_length=200, blank=True, db_index=True)  # "provider:job_id"
    primary_source_key = models.CharField(max_length=40)
    posted_at = models.DateTimeField(null=True, blank=True)  # only when the source states it
    first_discovered_at = models.DateTimeField()
    last_verified_at = models.DateTimeField(null=True, blank=True)
    last_accessed_at = models.DateTimeField(null=True, blank=True)
    last_access_error = models.CharField(max_length=60, blank=True)
    last_reposted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=ListingStatus.choices, default=ListingStatus.ACTIVE)
    user_state = models.CharField(max_length=10, choices=UserState.choices, default=UserState.DISCOVERED)
    saved_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-first_discovered_at", "-created_at"]
        indexes = [
            models.Index(fields=["owner", "user_state"]),
            models.Index(fields=["owner", "posted_at"]),
            models.Index(fields=["owner", "company_key"]),
        ]


class JobSourceReference(OwnedModel):
    """Where a listing was seen. One listing can have references from several sources."""

    listing = models.ForeignKey(JobListing, on_delete=models.CASCADE, related_name="source_references")
    source_key = models.CharField(max_length=40)
    external_id = models.CharField(max_length=300)
    source_url = models.URLField(max_length=2048, blank=True)
    fetched_at = models.DateTimeField()
    payload_hash = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["fetched_at"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "source_key", "external_id"], name="unique_job_source_reference")
        ]


class DuplicateKind(models.TextChoices):
    EXACT = "exact"
    PROBABLE = "probable"


class DuplicateDecision(models.TextChoices):
    AUTO_MERGED = "auto_merged"
    PENDING = "pending"
    DUPLICATE = "duplicate"
    NOT_DUPLICATE = "not_duplicate"


class JobDeduplicationRecord(OwnedModel):
    """Why two listings were (or might be) the same job.

    ``auto_merged`` exact matches have no ``other_listing``: the second copy was never created.
    After a confirmed ``duplicate`` merge the other listing is deleted and the field becomes null.
    """

    listing = models.ForeignKey(JobListing, on_delete=models.CASCADE, related_name="dedup_records")
    other_listing = models.ForeignKey(JobListing, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=10, choices=DuplicateKind.choices)
    score = models.FloatField()
    reasons = models.JSONField(default=list)
    decision = models.CharField(max_length=15, choices=DuplicateDecision.choices, default=DuplicateDecision.PENDING)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["listing", "other_listing"], name="unique_dedup_pair"),
        ]


class SearchRunStatus(models.TextChoices):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    FAILED = "failed"


class JobSearchRun(OwnedModel):
    search_profile = models.ForeignKey(
        "preferences.CareerSearchProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    query = models.JSONField(default=dict)
    status = models.CharField(max_length=25, choices=SearchRunStatus.choices, default=SearchRunStatus.PENDING)
    sources = models.JSONField(default=list)
    totals = models.JSONField(default=dict)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class MatchCategory(models.TextChoices):
    STRONG = "strong"
    GOOD = "good"
    PARTIAL = "partial"
    POOR = "poor"
    ELIGIBILITY_UNCLEAR = "eligibility_unclear"


class JobMatch(OwnedModel):
    """A fit estimate of one listing against one version of the user's verified profile (Phase 3)."""

    listing = models.ForeignKey(JobListing, on_delete=models.CASCADE, related_name="matches")
    search_profile = models.ForeignKey(
        "preferences.CareerSearchProfile", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    profile_version = models.PositiveIntegerField()
    score = models.PositiveSmallIntegerField()
    category = models.CharField(max_length=20, choices=MatchCategory.choices)
    report = models.JSONField()
    explanation_source = models.CharField(max_length=13)  # "llm" | "deterministic"
    workflow = models.ForeignKey(
        "agents.AgentWorkflow", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    computed_at = models.DateTimeField()

    class Meta:
        ordering = ["-computed_at"]
        indexes = [models.Index(fields=["owner", "listing", "-computed_at"]), models.Index(fields=["owner", "score"])]
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "listing", "profile_version", "search_profile"], name="unique_job_match"
            ),
            # NULLs are distinct in unique constraints, so the "no search profile" case needs its own.
            models.UniqueConstraint(
                fields=["owner", "listing", "profile_version"],
                condition=models.Q(search_profile__isnull=True),
                name="unique_job_match_without_profile",
            ),
        ]
