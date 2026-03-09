"""Rate-limiter and cooldown primitives."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


@dataclass(slots=True, frozen=True)
class LimitDecision:
    allowed: bool
    retry_after_seconds: int


class UserRateLimiter:
    """Sliding-window limiter by user ID with adaptive capacity."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self._base_max = max_requests
        self._max_requests = max_requests
        self._window = timedelta(seconds=window_seconds)
        self._timestamps: dict[int, deque[datetime]] = {}
        self._lock = asyncio.Lock()

    async def check(self, user_id: int) -> LimitDecision:
        now = datetime.now(tz=timezone.utc)
        border = now - self._window
        async with self._lock:
            queue = self._timestamps.setdefault(user_id, deque())
            while queue and queue[0] <= border:
                queue.popleft()

            if len(queue) >= self._max_requests:
                retry_after = int((queue[0] + self._window - now).total_seconds())
                return LimitDecision(False, max(retry_after, 1))

            queue.append(now)
            return LimitDecision(True, 0)

    async def tighten(self, factor: float = 0.5) -> None:
        """Reduce capacity (e.g. when upstream API signals rate-limiting)."""
        async with self._lock:
            reduced = max(1, int(self._max_requests * factor))
            self._max_requests = reduced

    async def restore(self) -> None:
        """Restore original capacity."""
        async with self._lock:
            self._max_requests = self._base_max


class PairCooldownManager:
    """Per-user and per-pair cooldown manager."""

    def __init__(self, cooldown_seconds: int) -> None:
        self._cooldown = timedelta(seconds=cooldown_seconds)
        self._last_request: dict[tuple[int, str], datetime] = {}
        self._lock = asyncio.Lock()

    async def check(self, user_id: int, pair: str) -> LimitDecision:
        now = datetime.now(tz=timezone.utc)
        key = (user_id, pair.upper())
        async with self._lock:
            last_time = self._last_request.get(key)
            if last_time is None:
                self._last_request[key] = now
                return LimitDecision(True, 0)

            delta = now - last_time
            if delta >= self._cooldown:
                self._last_request[key] = now
                return LimitDecision(True, 0)

            retry_after = int((self._cooldown - delta).total_seconds())
            return LimitDecision(False, max(retry_after, 1))

    async def force_update(self, user_id: int, pair: str) -> None:
        async with self._lock:
            self._last_request[(user_id, pair.upper())] = datetime.now(tz=timezone.utc)
