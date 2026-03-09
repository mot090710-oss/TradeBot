"""Market data provider interface."""

from __future__ import annotations

from typing import Protocol

import pandas as pd


class MarketDataProvider(Protocol):
    """Abstract market data provider used by strategies/use-cases."""

    async def symbol_exists(self, pair: str) -> bool:
        """Check if a symbol exists on exchange."""

    async def get_ohlcv(self, pair: str, timeframe: str, limit: int) -> pd.DataFrame:
        """Fetch OHLCV dataframe with columns: timestamp, open, high, low, close, volume."""

    async def close(self) -> None:
        """Release provider resources."""
