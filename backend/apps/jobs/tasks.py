from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(acks_late=True, soft_time_limit=600, time_limit=660)
def run_job_search(run_id: str) -> None:
    services.execute_search_run(run_id)


@shared_task
def mark_stale_listings() -> int:
    return services.mark_stale_listings()
