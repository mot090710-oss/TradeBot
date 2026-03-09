"""Circuit breaker pattern for protecting external API calls."""

from __future__ import annotations

import asyncio
import time
from enum import Enum


class CircuitState(Enum):
    CLOSED = "closed"       # Normal operation
    OPEN = "open"           # Failing, reject requests
    HALF_OPEN = "half_open" # Testing if service recovered


class CircuitBreakerOpen(Exception):
    """Raised when circuit breaker is open and request is rejected."""

    def __init__(self, retry_after: float) -> None:
        self.retry_after = retry_after
        super().__init__(f"Circuit breaker open. Retry after {retry_after:.1f}s")


class CircuitBreaker:
    """Async circuit breaker that trips after N consecutive failures.

    States:
    - CLOSED: requests pass through normally, failures are counted.
    - OPEN: all requests are immediately rejected for `recovery_timeout` seconds.
    - HALF_OPEN: one probe request is allowed; success resets, failure re-opens.
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 30.0,
        half_open_max_calls: int = 1,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout
        self._half_open_max_calls = half_open_max_calls

        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._last_failure_time: float = 0.0
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    @property
    def failure_count(self) -> int:
        return self._failure_count

    async def call(self, coro_factory):  # type: ignore[no-untyped-def]
        """Execute an async callable through the circuit breaker.

        Args:
            coro_factory: An async callable (no-arg) that returns the result.
        """
        async with self._lock:
            self._maybe_transition_to_half_open()

            if self._state == CircuitState.OPEN:
                remaining = self._recovery_timeout - (time.monotonic() - self._last_failure_time)
                raise CircuitBreakerOpen(retry_after=max(remaining, 0.0))

            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_calls >= self._half_open_max_calls:
                    remaining = self._recovery_timeout - (time.monotonic() - self._last_failure_time)
                    raise CircuitBreakerOpen(retry_after=max(remaining, 0.0))
                self._half_open_calls += 1

        try:
            result = await coro_factory()
        except Exception:
            await self._on_failure()
            raise
        else:
            await self._on_success()
            return result

    async def _on_success(self) -> None:
        async with self._lock:
            self._failure_count = 0
            self._half_open_calls = 0
            self._state = CircuitState.CLOSED

    async def _on_failure(self) -> None:
        async with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.monotonic()

            if self._state == CircuitState.HALF_OPEN:
                self._state = CircuitState.OPEN
                self._half_open_calls = 0
            elif self._failure_count >= self._failure_threshold:
                self._state = CircuitState.OPEN

    def _maybe_transition_to_half_open(self) -> None:
        if self._state == CircuitState.OPEN:
            elapsed = time.monotonic() - self._last_failure_time
            if elapsed >= self._recovery_timeout:
                self._state = CircuitState.HALF_OPEN
                self._half_open_calls = 0
