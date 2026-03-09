"""Simple asynchronous TTL cache."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


@dataclass(slots=True)
class _CacheEntry(Generic[V]):
    value: V
    expires_at: datetime


class TTLCache(Generic[K, V]):
    """In-memory cache with per-entry expiration."""

    def __init__(self, ttl_seconds: int) -> None:
        self._ttl = timedelta(seconds=ttl_seconds)
        self._data: dict[K, _CacheEntry[V]] = {}
        self._lock = asyncio.Lock()

    async def get(self, key: K) -> V | None:
        """Get value by key if not expired."""

        now = datetime.now(tz=timezone.utc)
        async with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            if entry.expires_at <= now:
                self._data.pop(key, None)
                return None
            return entry.value

    async def set(self, key: K, value: V) -> None:
        """Set a key to value with default TTL."""

        expires_at = datetime.now(tz=timezone.utc) + self._ttl
        async with self._lock:
            self._data[key] = _CacheEntry(value=value, expires_at=expires_at)

    async def invalidate(self, key: K) -> None:
        async with self._lock:
            self._data.pop(key, None)

    async def clear(self) -> None:
        async with self._lock:
            self._data.clear()
