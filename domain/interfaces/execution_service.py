"""Execution service interface (stub for future trading integration)."""

from __future__ import annotations

from typing import Protocol


class ExecutionService(Protocol):
    """Contract for placing/canceling orders."""

    async def place_order(self, payload: dict[str, object]) -> str:
        """Place order and return order ID."""

    async def cancel_order(self, order_id: str) -> bool:
        """Cancel order by ID."""
