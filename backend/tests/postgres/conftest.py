"""Concurrency tests with real threads, one database connection each. PostgreSQL only.

``race`` holds the first caller inside its transaction at a chosen function, starts the second, waits
until PostgreSQL reports a backend waiting for a lock (or the second finishes), then lets the first go.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from django.db import connection, connections

from tests.api.conftest import _clean_media, _clear_outbox, _db, client, make_user, user  # noqa: F401 - fixtures
from tests.api.test_applications import facts, transport  # noqa: F401 - fixtures

WAIT = 20.0


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if connection.vendor == "postgresql":
        return
    skip = pytest.mark.skip(reason="Needs PostgreSQL: SQLite has no row locks. Set DATABASE_URL to a server.")
    for item in items:
        if "/tests/postgres/" in str(item.path):
            item.add_marker(skip)


@dataclass
class Outcome:
    value: Any = None
    error: BaseException | None = None

    @property
    def code(self) -> str:
        """The DomainError code, or "ok"."""
        if self.error is None:
            return "ok"
        return getattr(self.error, "error_code", type(self.error).__name__)


@dataclass
class Race:
    first: Outcome
    second: Outcome
    blocked: bool  # the second caller was seen waiting for a lock held by the first


def lock_waiters() -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
        )
        return int(cursor.fetchone()[0])


def _run(fn: Callable[[], Any], outcome: Outcome) -> None:
    try:
        outcome.value = fn()
    except BaseException as exc:  # reported to the test thread
        outcome.error = exc
    finally:
        connections.close_all()


@pytest.fixture
def race(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Race]:
    def run(
        first: Callable[[], Any], second: Callable[[], Any], *, pause: tuple[Any, str], before: bool = False
    ) -> Race:
        """``first`` stops after (or ``before``) its call of ``pause[0].pause[1]``."""
        module, name = pause
        real = getattr(module, name)
        reached, resume = threading.Event(), threading.Event()

        def hold() -> None:
            if threading.current_thread().name == "first" and not reached.is_set():
                reached.set()
                assert resume.wait(WAIT), "the first caller was never released"

        def paused(*args: Any, **kwargs: Any) -> Any:
            if before:
                hold()
            value = real(*args, **kwargs)
            if not before:
                hold()
            return value

        monkeypatch.setattr(module, name, paused)
        results = Outcome(), Outcome()
        one = threading.Thread(target=_run, args=(first, results[0]), name="first")
        two = threading.Thread(target=_run, args=(second, results[1]), name="second")
        blocked = False
        one.start()
        try:
            assert reached.wait(WAIT), f"the first caller never reached {name}: {results[0].error!r}"
            two.start()
            deadline = time.monotonic() + WAIT
            while time.monotonic() < deadline and two.is_alive() and not blocked:
                blocked = lock_waiters() > 0
                time.sleep(0.02)
        finally:
            resume.set()
            one.join(WAIT)
            if two.ident is not None:
                two.join(WAIT)
            monkeypatch.setattr(module, name, real)
        assert not one.is_alive(), "deadlock or hang"
        assert not two.is_alive(), "deadlock or hang"
        return Race(*results, blocked)

    return run
