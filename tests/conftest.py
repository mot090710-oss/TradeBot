"""Shared test fixtures and fakes."""


from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd
import pytest

from domain.interfaces.market_errors import MarketTimeoutError
from domain.models.signal import Signal


def make_ohlcv(
    length: int,
    *,
    start_price: float = 100.0,
    step: float = 0.5,
    volume: float = 1_000.0,
    flat: bool = False,
    zero_atr: bool = False,
) -> pd.DataFrame:
    rows: list[list[float]] = []
    price = start_price
    for i in range(length):
        if not flat:
            price += step
        open_px = price
        close_px = price
        if zero_atr:
            high_px = close_px
            low_px = close_px
        else:
            high_px = close_px + 1.0
            low_px = close_px - 1.0
        rows.append([i * 60_000, open_px, high_px, low_px, close_px, volume])
    return pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])


class FakeMarketProvider:
    """In-memory market provider for tests."""

    def __init__(self, data: dict[tuple[str, str], pd.DataFrame], timeout: bool = False) -> None:
        self._data = data
        self._timeout = timeout

    async def symbol_exists(self, pair: str) -> bool:
        return any(key_pair == pair for key_pair, _ in self._data.keys())

    async def get_ohlcv(self, pair: str, timeframe: str, limit: int) -> pd.DataFrame:
        if self._timeout:
            raise MarketTimeoutError("timeout")
        key = (pair, timeframe)
        df = self._data[key]
        return df.tail(limit).copy(deep=True)

    async def close(self) -> None:
        return None


class FakeRepository:
    """Simple repository storing signals in memory."""

    def __init__(self) -> None:
        self.items: list[tuple[int, Signal]] = []
        self.trades: list[dict] = []

    async def init(self) -> None:
        return None

    async def save_signal(self, user_id: int, signal: Signal) -> int:
        self.items.append((user_id, signal))
        return len(self.items)

    async def get_last_signal(self, user_id: int, mode: str) -> Signal | None:
        for uid, signal in reversed(self.items):
            if uid == user_id and signal.mode == mode:
                return signal
        return None

    async def open_trade(self, user_id: int, signal: Signal) -> int:
        trade = {"user_id": user_id, "pair": signal.pair, "direction": signal.direction, "status": "OPEN"}
        self.trades.append(trade)
        return len(self.trades)

    async def get_open_trades(self, user_id: int) -> list[dict]:
        return [t for t in self.trades if t.get("user_id") == user_id and t.get("status") == "OPEN"]

    async def get_all_open_trades(self) -> list[dict]:
        return [t for t in self.trades if t.get("status") == "OPEN"]

    async def close_trade(self, trade_id: int, status: str, close_price: str, pnl_r: str) -> None:
        if 0 < trade_id <= len(self.trades):
            self.trades[trade_id - 1]["status"] = status

    async def get_user_stats(self, user_id: int) -> dict:
        closed = [t for t in self.trades if t.get("user_id") == user_id and t.get("status") != "OPEN"]
        wins = sum(1 for t in closed if t.get("status") == "WIN")
        losses = sum(1 for t in closed if t.get("status") == "LOSS")
        return {
            "total": len(closed),
            "wins": wins,
            "losses": losses,
            "open": len([t for t in self.trades if t.get("user_id") == user_id and t.get("status") == "OPEN"]),
            "winrate": (wins / len(closed) * 100) if closed else 0.0,
            "avg_pnl": 0.0,
        }

    async def close(self) -> None:
        return None


class FakeClock:
    """Deterministic clock for tests."""

    def now(self) -> datetime:
        return datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def decimal_two() -> Decimal:
    return Decimal("2")
