"""Consistent error bodies: {"error": {"code", "message", "details"}}."""

from __future__ import annotations

from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler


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


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = exception_handler(exc, context)
    if response is None:
        return None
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
