from __future__ import annotations

from celery import shared_task

from . import preparation


@shared_task(ignore_result=True, soft_time_limit=120, time_limit=150)
def prepare_application(owner_id: str, application_id: str, tone: str | None = None, length: str | None = None) -> None:
    preparation.run_preparation(owner_id, application_id, tone, length)
