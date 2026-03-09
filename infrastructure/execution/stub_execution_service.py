"""Stub execution service for future order routing integration."""

from __future__ import annotations

from domain.interfaces.execution_service import ExecutionService


class StubExecutionService(ExecutionService):
    """No-op execution adapter used in MVP."""

    async def place_order(self, payload: dict[str, object]) -> str:
        del payload
        return "stub-order-id"

    async def cancel_order(self, order_id: str) -> bool:
        del order_id
        return True
