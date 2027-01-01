"""Consistent error bodies: {"error": {"code", "message", "details"}}."""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.db import IntegrityError, OperationalError
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler

from .db import is_transient

logger = logging.getLogger(__name__)


class DomainError(APIException):
    """Raised by services for rule violations that the client can act on."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_request"

    def __init__(self, code: str, message: str, *, status_code: int | None = None, details: Any = None) -> None:
        super().__init__(detail=message, code=code)
        self.error_code = code
        self.details = details
        if status_code is not None:
            self.status_code = status_code


def _server_error(exc: Exception, context: dict[str, Any]) -> Response:
    """Unexpected failures still answer with the standard JSON body, so the UI can explain them."""
    logger.error("Unhandled API error", exc_info=exc)
    request_id = getattr(context.get("request"), "request_id", None)
    if isinstance(exc, OperationalError):
        code, message, status_code = "database_busy", "The database is busy. Try again in a few seconds.", 503
    else:
        code, status_code = "server_error", 500
        message = f"The server hit an unexpected error. Check the server log for request ID {request_id}."
        if settings.DEBUG:  # local use: name the failure so it can be reported without reading the log
            message += f" ({type(exc).__name__})"
    return Response({"error": {"code": code, "message": message, "details": None}}, status=status_code)


CONFLICT_MESSAGE = "This was changed at the same time by something else. Reload and try again."


def _report_conflict(context: dict[str, Any], kind: str) -> None:
    from apps.audit.services import observe

    request = context.get("request")
    try:
        observe("concurrency.conflict", actor=getattr(request, "user", None), kind=kind)
    except Exception:  # reporting must not replace the answer
        logger.warning("Could not record a concurrency conflict")


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, IntegrityError) or is_transient(exc):
        # The exception text can quote row values, so only its type is reported.
        _report_conflict(context, type(exc).__name__)
        exc = DomainError("conflict", CONFLICT_MESSAGE, status_code=409)
    elif isinstance(exc, DomainError) and exc.error_code == "conflict":
        _report_conflict(context, "stale_write")
    response = exception_handler(exc, context)
    if response is None:
        return _server_error(exc, context)
    if isinstance(exc, DomainError):
        code, message, details = exc.error_code, str(exc.detail), exc.details
    elif isinstance(exc, APIException):
        codes = exc.get_codes()
        code = codes if isinstance(codes, str) else "validation_error"
        if isinstance(response.data, dict) and set(response.data) == {"detail"}:
            message, details = str(response.data["detail"]), None
        else:
            message, details = "Some fields are invalid.", response.data
    else:  # pragma: no cover - DRF only returns responses for APIException subclasses and Http404
        code, message, details = "error", "Request failed.", None
    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response
