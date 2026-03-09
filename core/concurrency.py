"""Concurrency helpers for controlled outbound calls."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class AsyncRequestGate:
    """Wraps a semaphore to cap concurrent async jobs."""

    def __init__(self, limit: int) -> None:
        self._sem = asyncio.Semaphore(limit)

    async def run(self, func: Callable[..., Awaitable[T]], *args: object, **kwargs: object) -> T:
        async with self._sem:
            return await func(*args, **kwargs)
