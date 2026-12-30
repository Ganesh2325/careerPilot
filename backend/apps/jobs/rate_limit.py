"""Per-source token bucket stored in the Django cache (Redis in production, locmem in tests).

The bucket is shared by every user and worker, because the limit protects the provider.
The read-modify-write is not atomic across processes, so under heavy concurrency a few extra
requests can pass; the limits are set well below what providers tolerate to absorb that.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from django.core.cache import cache as default_cache


class TokenBucket:
    def __init__(
        self,
        key: str,
        *,
        rate_per_minute: int,
        capacity: int | None = None,
        cache: Any = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if rate_per_minute <= 0:
            raise ValueError("rate_per_minute must be positive")
        self.key = f"ratelimit:{key}"
        self.rate_per_second = rate_per_minute / 60.0
        self.capacity = float(capacity if capacity is not None else rate_per_minute)
        self._cache = cache or default_cache
        self._clock = clock

    def _state(self, now: float) -> float:
        stored = self._cache.get(self.key)
        if not stored:
            return self.capacity
        tokens, updated = stored
        return min(self.capacity, float(tokens) + max(0.0, now - float(updated)) * self.rate_per_second)

    def try_acquire(self, tokens: float = 1.0) -> bool:
        now = self._clock()
        available = self._state(now)
        allowed = available >= tokens
        remaining = available - tokens if allowed else available
        # Expire once a full bucket would have refilled; an absent key means "full".
        ttl = int(self.capacity / self.rate_per_second) + 1
        self._cache.set(self.key, (remaining, now), ttl)
        return allowed

    def retry_after(self, tokens: float = 1.0) -> float:
        missing = tokens - self._state(self._clock())
        return max(0.0, missing / self.rate_per_second)


def source_bucket(source_key: str, per_minute: int) -> TokenBucket:
    return TokenBucket(f"job_source:{source_key}", rate_per_minute=per_minute)
