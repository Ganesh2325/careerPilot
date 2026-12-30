"""Jobs the user typed in. Nothing is fetched."""

from __future__ import annotations

import uuid
from datetime import datetime

from .base import (
    JobSourceAdapter,
    JobState,
    JobValidation,
    NormalizedJob,
    PermissionStatus,
    SourceError,
    SourceMetadata,
    SourcePage,
    SourceQuery,
    SourceType,
)

METADATA = SourceMetadata(
    key="manual",
    name="Added by you",
    source_type=SourceType.MANUAL,
    permission_status=PermissionStatus.PERMITTED,
    access_method="Entered by the user",
    docs_url=None,
    terms_url=None,
    terms_reviewed_at=None,
    rate_limit_per_minute=60,
    supports_search=False,
)


class ManualAdapter(JobSourceAdapter):
    def get_source_metadata(self) -> SourceMetadata:
        return METADATA

    def build_job(
        self,
        *,
        title: str,
        company_name: str,
        description_text: str,
        location_text: str = "",
        apply_url: str = "",
        posted_at: datetime | None = None,
        work_mode: str | None = None,
    ) -> NormalizedJob:
        return NormalizedJob(
            source_key=METADATA.key,
            external_id=uuid.uuid4().hex,
            title=title.strip(),
            company_name=company_name.strip(),
            location_text=location_text.strip(),
            description_html_or_text=description_text,
            apply_url=apply_url.strip(),
            source_url=apply_url.strip(),
            posted_at=posted_at,
            work_mode_hint=work_mode,
        )

    def search_jobs(self, query: SourceQuery, cursor: str | None = None) -> SourcePage:
        raise SourceError("Manual entries are not searchable.", code="not_supported")

    def get_job_details(self, external_id: str) -> NormalizedJob:
        raise SourceError("Manual entries are stored only in CareerPilot.", code="not_supported")

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        return JobValidation(JobState.UNKNOWN, "Manual entries cannot be checked automatically.")
