"""Liveness and readiness checks. Readiness reports each dependency separately."""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView


def _check(fn) -> dict[str, str]:  # type: ignore[no-untyped-def]
    try:
        detail = fn()
        return {"status": "ok", **({"detail": detail} if detail else {})}
    except Exception as exc:
        return {"status": "error", "detail": exc.__class__.__name__}


def _database() -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _cache() -> None:
    key = f"health:{uuid.uuid4().hex}"
    cache.set(key, "1", 5)
    if cache.get(key) != "1":
        raise RuntimeError("cache read-back failed")


def _storage() -> None:
    name = default_storage.save(f"health/{uuid.uuid4().hex}", ContentFile(b"ok"))
    default_storage.delete(name)


def _queue() -> str:
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return "eager mode (tasks run in-process)"
    from config.celery import app

    replies = app.control.ping(timeout=1.0)
    if not replies:
        raise RuntimeError("no worker replied")
    return f"{len(replies)} worker(s)"


def _ai_provider() -> dict[str, str]:
    """Configuration only; no network call is made."""
    from apps.agents.llm import provider_info

    info = provider_info()
    if info.configured:
        return {
            "status": "ok",
            "detail": f"{info.name} configured (fast: {info.model_fast}, standard: {info.model_standard})",
            "provider": info.name,
            "model_fast": info.model_fast,
            "model_standard": info.model_standard,
        }
    if info.name == "gemini":
        return {"status": "not_configured", "detail": "LLM_PROVIDER is gemini but GEMINI_API_KEY is empty."}
    if info.name == "unknown":
        return {"status": "not_configured", "detail": "LLM_PROVIDER has an unknown value."}
    return {"status": "not_configured", "detail": "No LLM configured; the labeled mock provider is used."}


class LiveView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list[type] = []
    throttle_classes: list[type] = []

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class ReadyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list[type] = []
    throttle_classes: list[type] = []

    @extend_schema(responses={200: dict, 503: dict})
    def get(self, request: Request) -> Response:
        checks = {
            "database": _check(_database),
            "cache": _check(_cache),
            "object_storage": _check(_storage),
            "task_queue": _check(_queue),
            "ai_provider": _ai_provider(),
        }
        required = ("database", "cache", "object_storage", "task_queue")
        healthy = all(checks[name]["status"] == "ok" for name in required)
        return Response({"status": "ok" if healthy else "degraded", "checks": checks}, status=200 if healthy else 503)
