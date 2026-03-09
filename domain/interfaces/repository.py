"""Repository interface for signal persistence."""

from __future__ import annotations

from typing import Any, Protocol

from domain.models.signal import Signal


class SignalRepository(Protocol):
    """Persistence contract for signals."""

    async def init(self) -> None:
        """Initialize persistence resources."""

    async def save_signal(self, user_id: int, signal: Signal) -> int:
        """Store a signal and return persistent ID."""

    async def get_last_signal(self, user_id: int, mode: str) -> Signal | None:
        """Return the latest signal by user and mode."""

    async def open_trade(self, user_id: int, signal: Signal) -> int:
        """Open a paper trade from a signal and return trade ID."""

    async def get_open_trades(self, user_id: int) -> list[dict[str, Any]]:
        """Return all open trades for a user."""

    async def get_all_open_trades(self) -> list[dict[str, Any]]:
        """Return all open trades across all users (for background monitor)."""

    async def close_trade(
        self, trade_id: int, status: str, close_price: str, pnl_r: str
    ) -> None:
        """Close a trade with outcome status."""

    async def get_user_stats(self, user_id: int) -> dict[str, Any]:
        """Return aggregated stats for a user."""

    async def close(self) -> None:
        """Release persistence resources."""


class SubscriptionRepository(Protocol):
    """Persistence contract for user pair subscriptions."""

    async def init(self) -> None:
        """Initialize subscription tables."""

    async def subscribe(self, user_id: int, pair: str, mode: str) -> bool:
        """Add subscription. Returns True if new, False if already existed."""

    async def unsubscribe(self, user_id: int, pair: str, mode: str) -> bool:
        """Remove subscription. Returns True if removed, False if not found."""

    async def get_user_subscriptions(self, user_id: int) -> list[dict[str, str]]:
        """Return all subscriptions for a user."""

    async def get_subscribers(self, pair: str, mode: str) -> list[int]:
        """Return all user_ids subscribed to a given pair+mode."""

    async def close(self) -> None:
        """Release resources."""
