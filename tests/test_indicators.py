"""Indicator edge-case tests."""

from __future__ import annotations

import pytest

from conftest import FakeMarketProvider, make_ohlcv
from domain.strategies.base_strategy import InsufficientDataError
from domain.strategies.scalp_strategy import ScalpStrategy
from domain.strategies.swing_strategy import SwingStrategy


@pytest.mark.asyncio
async def test_swing_raises_on_not_enough_candles() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(10),
            (pair, "1h"): make_ohlcv(504),
            (pair, "4h"): make_ohlcv(20),
        }
    )
    strategy = SwingStrategy()

    with pytest.raises(InsufficientDataError):
        await strategy.analyze(pair=pair, market_provider=provider)


@pytest.mark.asyncio
async def test_scalp_raises_on_zero_atr() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1m"): make_ohlcv(220, flat=True, zero_atr=True),
            (pair, "15m"): make_ohlcv(120, flat=True, zero_atr=True),
        }
    )
    strategy = ScalpStrategy()

    with pytest.raises(InsufficientDataError):
        await strategy.analyze(pair=pair, timeframe="1m", market_provider=provider)
