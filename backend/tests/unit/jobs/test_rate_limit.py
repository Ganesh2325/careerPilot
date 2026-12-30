from __future__ import annotations

from typing import Any

import pytest

from apps.jobs.rate_limit import TokenBucket


class DictCache:
    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key: str) -> Any:
        return self.data.get(key)

    def set(self, key: str, value: Any, timeout: int | None = None) -> None:
        self.data[key] = value


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


def test_bucket_allows_burst_then_refills_at_rate() -> None:
    clock, cache = Clock(), DictCache()
    bucket = TokenBucket("src", rate_per_minute=60, capacity=3, cache=cache, clock=clock)
    assert [bucket.try_acquire() for _ in range(4)] == [True, True, True, False]
    assert bucket.retry_after() == pytest.approx(1.0)
    clock.now += 1.0
    assert bucket.try_acquire() is True
    assert bucket.try_acquire() is False
    clock.now += 60
    assert [bucket.try_acquire() for _ in range(4)] == [True, True, True, False]  # never above capacity


def test_buckets_are_shared_through_the_cache() -> None:
    clock, cache = Clock(), DictCache()
    first = TokenBucket("shared", rate_per_minute=1, cache=cache, clock=clock)
    second = TokenBucket("shared", rate_per_minute=1, cache=cache, clock=clock)
    assert first.try_acquire() is True
    assert second.try_acquire() is False


def test_works_with_django_cache() -> None:
    from django.core.cache import cache

    cache.clear()
    bucket = TokenBucket("django-cache-test", rate_per_minute=2)
    assert [bucket.try_acquire() for _ in range(3)] == [True, True, False]


def test_rate_must_be_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        TokenBucket("x", rate_per_minute=0)
