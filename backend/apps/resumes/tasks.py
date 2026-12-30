from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(autoretry_for=(OSError,), retry_backoff=5, retry_jitter=True, max_retries=services.MAX_EXTRACTION_ATTEMPTS)
def extract_resume_version(version_id: str) -> None:
    services.run_extraction(version_id)


@shared_task
def purge_deleted_resumes() -> int:
    return services.purge_deleted_resumes()


@shared_task
def recover_stuck_extractions() -> int:
    return services.recover_stuck_extractions()


# Routed to the "agents" queue by name (config/settings/base.py CELERY_TASK_ROUTES).
@shared_task(acks_late=True, soft_time_limit=120, time_limit=150)
def run_resume_generation(generation_id: str) -> None:
    from .generation import run_generation

    run_generation(generation_id)
