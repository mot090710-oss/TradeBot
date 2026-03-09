"""In-memory metrics collector for MVP observability."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass


@dataclass(slots=True)
class MetricsSnapshot:
    """Serializable metrics snapshot."""

    total_requests: int
    signal_generations: int
    exchange_requests: int
    errors: int
    avg_signal_latency_ms: float
    error_rate: float


class MetricsCollector:
    """Collects lightweight counters and timing information."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._total_requests = 0
        self._signal_generations = 0
        self._exchange_requests = 0
        self._errors = 0
        self._latency_sum_ms = 0.0

    async def increment_request(self) -> None:
        async with self._lock:
            self._total_requests += 1

    async def increment_signal_generation(self) -> None:
        async with self._lock:
            self._signal_generations += 1

    async def increment_exchange_request(self) -> None:
        async with self._lock:
            self._exchange_requests += 1

    async def increment_error(self) -> None:
        async with self._lock:
            self._errors += 1

    async def record_signal_latency(self, latency_ms: float) -> None:
        async with self._lock:
            self._latency_sum_ms += max(latency_ms, 0.0)

    async def snapshot(self) -> MetricsSnapshot:
        async with self._lock:
            avg_latency = (
                self._latency_sum_ms / self._signal_generations
                if self._signal_generations
                else 0.0
            )
            error_rate = (
                (self._errors / self._total_requests) if self._total_requests else 0.0
            )
            return MetricsSnapshot(
                total_requests=self._total_requests,
                signal_generations=self._signal_generations,
                exchange_requests=self._exchange_requests,
                errors=self._errors,
                avg_signal_latency_ms=avg_latency,
                error_rate=error_rate,
            )
