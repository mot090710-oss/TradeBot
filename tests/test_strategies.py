"""Strategy behavior tests."""

from __future__ import annotations

import pytest

from conftest import FakeMarketProvider, make_ohlcv
from domain.strategies.base_strategy import InsufficientDataError
from domain.strategies.scalp_strategy import ScalpStrategy
from domain.strategies.swing_strategy import SwingStrategy
from domain.strategies.position_strategy import PositionStrategy


@pytest.mark.asyncio
async def test_swing_long_direction_and_levels() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(80, start_price=100, step=1.0),
            (pair, "1h"): make_ohlcv(504, start_price=150, step=0.3),
            (pair, "4h"): make_ohlcv(160, start_price=200, step=0.5),
        }
    )
    strategy = SwingStrategy()
    result = await strategy.analyze(pair=pair, market_provider=provider)

    assert result.direction == "LONG"
    assert result.stop_loss < result.entry < result.take_profit


@pytest.mark.asyncio
async def test_swing_short_direction_and_levels() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(80, start_price=500, step=-1.0),
            (pair, "1h"): make_ohlcv(504, start_price=400, step=-0.3),
            (pair, "4h"): make_ohlcv(160, start_price=300, step=-0.5),
        }
    )
    strategy = SwingStrategy()
    result = await strategy.analyze(pair=pair, market_provider=provider)

    assert result.direction == "SHORT"
    assert result.take_profit < result.entry < result.stop_loss


@pytest.mark.asyncio
async def test_scalp_invalid_timeframe_rejected() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "5m"): make_ohlcv(220, start_price=100, step=0.01),
            (pair, "15m"): make_ohlcv(120, start_price=100, step=0.01),
        }
    )
    strategy = ScalpStrategy()

    with pytest.raises(InsufficientDataError):
        await strategy.analyze(pair=pair, timeframe="7m", market_provider=provider)


@pytest.mark.asyncio
async def test_scalp_supports_2m_via_aggregation() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1m"): make_ohlcv(480, start_price=100, step=0.25),
            (pair, "15m"): make_ohlcv(120, start_price=100, step=0.1),
        }
    )
    strategy = ScalpStrategy()
    result = await strategy.analyze(pair=pair, timeframe="2m", market_provider=provider)
    assert result.timeframe == "2m"


# ── Position (Futures) strategy tests ─────────────────────────────────────


@pytest.mark.asyncio
async def test_position_long_direction_and_levels() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1w"): make_ohlcv(60, start_price=100, step=1.0),
            (pair, "1d"): make_ohlcv(120, start_price=150, step=0.5),
            (pair, "4h"): make_ohlcv(160, start_price=200, step=0.3),
        }
    )
    strategy = PositionStrategy()
    result = await strategy.analyze(pair=pair, market_provider=provider)

    assert result.direction == "LONG"
    assert result.stop_loss < result.entry < result.take_profit
    assert result.timeframe == "1d"


@pytest.mark.asyncio
async def test_position_short_direction_and_levels() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1w"): make_ohlcv(60, start_price=500, step=-1.0),
            (pair, "1d"): make_ohlcv(120, start_price=400, step=-0.5),
            (pair, "4h"): make_ohlcv(160, start_price=300, step=-0.3),
        }
    )
    strategy = PositionStrategy()
    result = await strategy.analyze(pair=pair, market_provider=provider)

    assert result.direction == "SHORT"
    assert result.take_profit < result.entry < result.stop_loss


@pytest.mark.asyncio
async def test_position_insufficient_weekly_data() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1w"): make_ohlcv(10, start_price=100, step=1.0),
            (pair, "1d"): make_ohlcv(120, start_price=150, step=0.5),
            (pair, "4h"): make_ohlcv(160, start_price=200, step=0.3),
        }
    )
    strategy = PositionStrategy()
    with pytest.raises(InsufficientDataError):
        await strategy.analyze(pair=pair, market_provider=provider)


@pytest.mark.asyncio
async def test_position_snapshot_has_expected_keys() -> None:
    pair = "ETH/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1w"): make_ohlcv(60, start_price=100, step=0.5),
            (pair, "1d"): make_ohlcv(120, start_price=120, step=0.3),
            (pair, "4h"): make_ohlcv(160, start_price=140, step=0.2),
        }
    )
    strategy = PositionStrategy()
    result = await strategy.analyze(pair=pair, market_provider=provider)

    snap = result.indicators_snapshot
    for key in ("SMA20_W", "EMA21_W", "CLOSE_W", "SMA50_D", "EMA21_D",
                "ATR_D", "ADX_D", "RSI_D", "VOL_D", "VOL_SMA_D",
                "WEEKLY_ALIGNED", "RSI_EXTREME"):
        assert key in snap, f"Missing key {key} in snapshot"


@pytest.mark.asyncio
async def test_position_custom_atr_multipliers() -> None:
    """Verify custom ATR multipliers produce wider or narrower stops."""
    pair = "BTC/USDT"
    data = {
        (pair, "1w"): make_ohlcv(60, start_price=100, step=1.0),
        (pair, "1d"): make_ohlcv(120, start_price=150, step=0.5),
        (pair, "4h"): make_ohlcv(160, start_price=200, step=0.3),
    }
    provider = FakeMarketProvider(data)

    from types import SimpleNamespace
    settings_wide = SimpleNamespace(futures_atr_sl_mult=3.0, futures_atr_tp_mult=6.0, futures_adx_flat_threshold=20)
    settings_narrow = SimpleNamespace(futures_atr_sl_mult=1.0, futures_atr_tp_mult=2.0, futures_adx_flat_threshold=20)

    wide = PositionStrategy(settings=settings_wide)
    narrow = PositionStrategy(settings=settings_narrow)

    r_wide = await wide.analyze(pair=pair, market_provider=provider)
    r_narrow = await narrow.analyze(pair=pair, market_provider=provider)

    assert r_wide.direction == r_narrow.direction
    assert abs(r_wide.entry - r_wide.stop_loss) > abs(r_narrow.entry - r_narrow.stop_loss)
