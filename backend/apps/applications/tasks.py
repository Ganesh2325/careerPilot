from __future__ import annotations

from celery import shared_task

from . import preparation, services


@shared_task(ignore_result=True, soft_time_limit=120, time_limit=150)
def prepare_application(
    owner_id: str, application_id: str, tone: str | None = None, length: str | None = None, token: str = ""
) -> None:
    preparation.run_preparation(owner_id, application_id, tone, length, token)


@shared_task(ignore_result=True)
def recover_stale_preparations() -> int:
    return preparation.recover_stale()


@shared_task(ignore_result=True)
def revalidate_approvals() -> int:
    """So that an approval ends when its job closes or ages out, without anyone opening it."""
    return services.sync_approvals()
