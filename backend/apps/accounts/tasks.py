from __future__ import annotations

from celery import shared_task
from django.conf import settings
from django.core.files.storage import default_storage
from django.core.mail import send_mail


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def send_email(*, to: str, subject: str, body: str) -> None:
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to])


@shared_task(autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def delete_stored_files(keys: list[str]) -> int:
    """Remove object-storage files after their database rows are gone. Safe to retry."""
    deleted = 0
    for key in keys:
        if key and default_storage.exists(key):
            default_storage.delete(key)
            deleted += 1
    return deleted


@shared_task
def build_data_export(export_id: str) -> None:
    from .privacy import run_data_export

    run_data_export(export_id)
