"""Transient database conflicts: recognising them, and retrying work that is safe to run again."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, TypeVar

from django.db import OperationalError, connection

# serialization_failure, deadlock_detected, lock_not_available
TRANSIENT_SQLSTATES = frozenset({"40001", "40P01", "55P03"})
ATTEMPTS = 3
F = TypeVar("F", bound=Callable[..., Any])


def is_transient(exc: BaseException) -> bool:
    return isinstance(exc, OperationalError) and getattr(exc.__cause__, "sqlstate", None) in TRANSIENT_SQLSTATES


def retry_on_conflict(fn: F) -> F:
    """Run ``fn`` again after a deadlock or serialization failure.

    Only for functions whose effects are all inside their own transactions. Nothing is retried when the
    caller already holds a transaction, because that transaction is what has to be repeated."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        outer = connection.in_atomic_block
        for attempt in range(1, ATTEMPTS + 1):
            try:
                return fn(*args, **kwargs)
            except OperationalError as exc:
                if outer or attempt == ATTEMPTS or not is_transient(exc):
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    return wrapper  # type: ignore[return-value]
