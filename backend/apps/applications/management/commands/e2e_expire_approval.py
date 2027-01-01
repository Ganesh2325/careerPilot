"""Browser tests only: make an application's active approval expire now."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.applications import services
from apps.applications.models import ApplicationApproval, ApprovalStatus


class Command(BaseCommand):
    help = "Expire the active approval of an application. Only with E2E_TESTING=true."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("application_id")

    def handle(self, *args: Any, **options: Any) -> None:
        if not settings.E2E_TESTING:
            raise CommandError("Refusing to run: E2E_TESTING is not true.")
        try:
            application_id = uuid.UUID(options["application_id"])
        except ValueError as exc:
            raise CommandError("The application id is not a UUID.") from exc
        approval = (
            ApplicationApproval.objects.select_related("application__owner")
            .filter(application_id=application_id, status=ApprovalStatus.ACTIVE)
            .first()
        )
        if approval is None:
            raise CommandError("That application has no active approval.")
        approval.expires_at = timezone.now() - timedelta(seconds=1)
        approval.save(update_fields=["expires_at", "updated_at"])
        services.refresh(approval.application)
        self.stdout.write("The approval expired.")
