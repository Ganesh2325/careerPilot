"""Shared behaviour for keyless or free-key job feeds (one HTTP API, no company board names)."""

from __future__ import annotations

from typing import Any

from connectors.http import HttpClientError, SafeHttpClient

from .base import JobSourceAdapter, JobState, JobValidation, NormalizedJob, SourceNotFound, source_error_from_http


class FeedAdapter(JobSourceAdapter):
    def __init__(self, client: SafeHttpClient) -> None:
        self._client = client

    def _get(self, url: str) -> Any:
        try:
            return self._client.get_json(url)
        except HttpClientError as exc:
            raise source_error_from_http(exc, source_name=self.get_source_metadata().name) from exc

    def get_job_details(self, external_id: str) -> NormalizedJob:
        raise SourceNotFound(f"{self.get_source_metadata().name} has no single-posting lookup here.")

    def validate_job(self, job: NormalizedJob) -> JobValidation:
        # Absence from a feed does not mean a posting closed, so never guess.
        return JobValidation(JobState.UNKNOWN, "Open the original posting to check it is still available.")
