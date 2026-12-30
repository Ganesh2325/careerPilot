"""Classified agent failures. ``code`` and ``message`` are safe to store and show to the user."""

from __future__ import annotations

TRANSIENT = "transient"
INVALID_OUTPUT = "invalid_output"
PERMANENT = "permanent"
CANCELLED = "cancelled"


class AgentError(Exception):
    kind = PERMANENT
    default_code = "agent_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code or self.default_code
        self.message = message

    @property
    def retryable(self) -> bool:
        return self.kind in {TRANSIENT, INVALID_OUTPUT}


class TransientError(AgentError):
    kind = TRANSIENT
    default_code = "transient_error"


class AgentTimeout(TransientError):
    default_code = "timeout"


class InvalidOutput(AgentError):
    kind = INVALID_OUTPUT
    default_code = "invalid_output"


class PermanentError(AgentError):
    default_code = "permanent_error"


class PermissionDenied(PermanentError):
    """A tool was called without the permission for it. Raised before the tool does any I/O."""

    default_code = "permission_denied"


class TaskCancelled(AgentError):
    kind = CANCELLED
    default_code = "cancelled"
