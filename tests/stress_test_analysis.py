"""Heavy validation stress-test for the new analysis features."""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from typing import Any

import pandas as pd
import pytest
from unittest.mock import MagicMock, AsyncMock

from domain.interfaces.market_provider import MarketDataProvider
from domain.strategies.scalp_strategy import ScalpStrategy
from domain.strategies.swing_strategy import SwingStrategy
from domain.scoring.scorer import SignalScorer
from config import Settings


def create_mock_ohlcv(
    price_pattern: list[float], 
    rsi_pattern: list[float] | None = None,
    volume_pattern: list[float] | None = None
) -> pd.DataFrame:
    """Create synthetic OHLCV data for specific scenarios."""
    size = len(price_pattern)
    df = pd.DataFrame({
        "timestamp": range(size),
        "open": price_pattern,
        "high": [p + 1 for p in price_pattern],
        "low": [p - 1 for p in price_pattern],
        "close": price_pattern,
        "volume": volume_pattern or [1000] * size
    })
    return df

@pytest.mark.asyncio
async def test_detects_rsi_bullish_divergence_scalp():
    """STRESS TEST: Verification of RSI Bullish Divergence detection in ScalpStrategy."""
    
    # Pattern: Price Lower Low (100 -> 90), but RSI Higher Low (20 -> 35)
    # We need enough data for TA-Lib/Pandas-TA (at least 30-40 bars)
    prices = [120]*50 + [110, 105, 100, 105, 102, 101, 95, 92, 90, 92]
    
    mock_provider = AsyncMock(spec=MarketDataProvider)
    mock_provider.get_ohlcv.side_effect = lambda pair, timeframe, limit: create_mock_ohlcv(prices)
    
    strat = ScalpStrategy()
    # Mocking aggregated and confirm data
    mock_provider.get_ohlcv.return_value = create_mock_ohlcv(prices)

    result = await strat.analyze(
        pair="BTC/USDT",
        market_provider=mock_provider,
        timeframe="1m"
    )
    
    # Check if divergence is found and added to reasons
    div_found = any("Бычья дивергенция" in r for r in result.reasons)
    print(f"\n[SCALP] Bullish Divergence Found: {div_found}")
    assert "RSI_DIV_BULL" in result.indicators_snapshot
    assert result.indicators_snapshot["RSI_DIV_BULL"] is True or div_found

@pytest.mark.asyncio
async def test_support_resistance_influence():
    """STRESS TEST: Check if price near support level boosts LONG score."""
    
    # Price oscillates around 100 (creating S/R) then drops to 100 again
    prices = [105, 100, 105, 100, 105, 100, 110, 115, 110, 105, 101]
    # S/R logic clusters 100 as support. 101 is near support.
    
    mock_provider = AsyncMock(spec=MarketDataProvider)
    mock_provider.get_ohlcv.return_value = create_mock_ohlcv(prices * 5) # Repeat to fill window
    
    strat = SwingStrategy() # Swing uses 4h data for S/R
    mock_provider.get_ohlcv.side_effect = [
        create_mock_ohlcv([120]*100), # Monthly (trend)
        create_mock_ohlcv(prices * 15), # 4h (S/R)
        create_mock_ohlcv([110]*1000), # 1h (Daily trend)
    ]

    result = await strat.analyze("ETH/USDT", mock_provider)
    
    # Check if S/R is in snapshot and reasons
    sr_in_reasons = any("Цена у поддержки" in r for r in result.reasons)
    print(f"\n[SWING] S/R Near Support Found: {sr_in_reasons}")
    assert result.indicators_snapshot["SR_SUPPORT"] > 0
    assert result.conditions["sr_confirmation"] is True

@pytest.mark.asyncio
async def test_btc_correlation_negative_influence():
    """STRESS TEST: BTC dropping inhibits ALT long score."""
    
    # Alt is pointing LONG, but BTC is dropping (SHORT)
    alt_prices = [90, 91, 92, 93, 94, 95] # Trend UP
    btc_prices = [60000, 59000, 58000, 57000] # Trend DOWN
    
    mock_provider = AsyncMock(spec=MarketDataProvider)
    
    def side_effect(pair, timeframe, limit):
        if "BTC" in pair: return create_mock_ohlcv(btc_prices * 10)
        return create_mock_ohlcv(alt_prices * 20)
        
    mock_provider.get_ohlcv.side_effect = side_effect
    
    strat = ScalpStrategy()
    result = await strat.analyze("SOL/USDT", mock_provider, timeframe="5m")
    
    # BTC disagrees
    btc_agrees = result.indicators_snapshot["BTC_AGREES"]
    print(f"\n[SCALP] BTC Correlation Agrees: {btc_agrees}")
    assert btc_agrees is False
    assert any("BTC тренд противоречит" in r for r in result.reasons)

if __name__ == "__main__":
    # Internal run for dev
    asyncio.run(test_detects_rsi_bullish_divergence_scalp())
