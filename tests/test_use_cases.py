"""Use-case edge-case tests (invalid ticker, timeout, missing symbol)."""

from __future__ import annotations

import logging

import pytest

from application.use_cases.errors import (
    InvalidTickerError,
    MarketUnavailableError,
    TickerNotFoundError,
)
from application.use_cases.generate_swing_signal import GenerateSwingSignalUseCase
from config import Settings
from conftest import FakeClock, FakeMarketProvider, FakeRepository, make_ohlcv
from core.events import EventDispatcher
from core.metrics import MetricsCollector
from core.rate_limiter import PairCooldownManager, UserRateLimiter
from domain.scoring.scorer import SignalScorer
from domain.strategies.swing_strategy import SwingStrategy


def _settings() -> Settings:
    return Settings(bot_token="x")


@pytest.mark.asyncio
async def test_use_case_rejects_invalid_ticker_format() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(80),
            (pair, "1h"): make_ohlcv(504),
            (pair, "4h"): make_ohlcv(160),
        }
    )
    use_case = GenerateSwingSignalUseCase(
        market_provider=provider,
        repository=FakeRepository(),
        strategy=SwingStrategy(),
        scorer=SignalScorer(),
        clock=FakeClock(),
        rate_limiter=UserRateLimiter(max_requests=10),
        cooldown_manager=PairCooldownManager(cooldown_seconds=1),
        settings=_settings(),
        event_dispatcher=EventDispatcher(logger=logging.getLogger("test")),
        metrics=MetricsCollector(),
        logger=logging.getLogger("test"),
    )

    with pytest.raises(InvalidTickerError):
        await use_case.execute(user_id=1, pair_raw="INVALID")


@pytest.mark.asyncio
async def test_use_case_returns_timeout_error() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(80),
            (pair, "1h"): make_ohlcv(504),
            (pair, "4h"): make_ohlcv(160),
        },
        timeout=True,
    )
    use_case = GenerateSwingSignalUseCase(
        market_provider=provider,
        repository=FakeRepository(),
        strategy=SwingStrategy(),
        scorer=SignalScorer(),
        clock=FakeClock(),
        rate_limiter=UserRateLimiter(max_requests=10),
        cooldown_manager=PairCooldownManager(cooldown_seconds=1),
        settings=_settings(),
        event_dispatcher=EventDispatcher(logger=logging.getLogger("test")),
        metrics=MetricsCollector(),
        logger=logging.getLogger("test"),
    )

    with pytest.raises(MarketUnavailableError):
        await use_case.execute(user_id=1, pair_raw=pair)


@pytest.mark.asyncio
async def test_use_case_symbol_not_found() -> None:
    pair = "BTC/USDT"
    provider = FakeMarketProvider(
        {
            (pair, "1M"): make_ohlcv(80),
            (pair, "1h"): make_ohlcv(504),
            (pair, "4h"): make_ohlcv(160),
        }
    )
    use_case = GenerateSwingSignalUseCase(
        market_provider=provider,
        repository=FakeRepository(),
        strategy=SwingStrategy(),
        scorer=SignalScorer(),
        clock=FakeClock(),
        rate_limiter=UserRateLimiter(max_requests=10),
        cooldown_manager=PairCooldownManager(cooldown_seconds=1),
        settings=_settings(),
        event_dispatcher=EventDispatcher(logger=logging.getLogger("test")),
        metrics=MetricsCollector(),
        logger=logging.getLogger("test"),
    )

    with pytest.raises(TickerNotFoundError):
        await use_case.execute(user_id=1, pair_raw="ETH/USDT")
