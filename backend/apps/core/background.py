"""Run slow work outside the HTTP request when there is no Celery worker (local mode without Redis).

One worker thread runs jobs one after another, which also keeps SQLite to a single background writer.
With ``BACKGROUND_THREAD`` off (tests, or a real Celery deployment) the function is called directly.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)
_executor: ThreadPoolExecutor | None = None


def _guarded(fn: Callable[..., Any], args: tuple[Any, ...]) -> None:
    close_old_connections()
    try:
        fn(*args)
    except Exception:
        logger.exception("Background job failed")
    finally:
        close_old_connections()


def run_in_background(fn: Callable[..., Any], *args: Any) -> None:
    global _executor
    if not settings.BACKGROUND_THREAD:
        fn(*args)
        return
    if _executor is None:
        _executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="careerpilot-bg")
    _executor.submit(_guarded, fn, args)
