"""Tests for the backtesting engine with real TP/SL simulation."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pandas as pd

from backtesting.engine import BacktestingEngine
from domain.models.signal import Signal


def _make_signal(
    direction: str = "LONG",
    entry: float = 100.0,
    stop_loss: float = 95.0,
    take_profit: float = 110.0,
) -> Signal:
    return Signal(
        pair="BTC/USDT",
        mode="SWING",
        timeframe="4h",
        direction=direction,
        entry=Decimal(str(entry)),
        stop_loss=Decimal(str(stop_loss)),
        take_profit=Decimal(str(take_profit)),
        strength="Medium",
        score=60,
        risk_reward_ratio=Decimal("2.00"),
        reasons=["test reason"],
        indicators_snapshot={"ATR": Decimal("5")},
        version="test",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


def _ohlcv_rising(length: int, start: float = 90.0, step: float = 1.0) -> pd.DataFrame:
    rows = []
    price = start
    for i in range(length):
        price += step
        rows.append([i * 60000, price, price + 2.0, price - 2.0, price, 1000.0])
    return pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])


def _ohlcv_falling(length: int, start: float = 120.0, step: float = 1.0) -> pd.DataFrame:
    rows = []
    price = start
    for i in range(length):
        price -= step
        rows.append([i * 60000, price, price + 2.0, price - 2.0, price, 1000.0])
    return pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])


def test_backtest_long_wins_when_tp_reached() -> None:
    ohlcv = _ohlcv_rising(120, start=90.0, step=0.5)
    signal = _make_signal(direction="LONG", entry=100.0, stop_loss=95.0, take_profit=110.0)
    generated = False

    def generator(window: pd.DataFrame) -> Signal | None:
        nonlocal generated
        if not generated and len(window) >= 55:
            generated = True
            return signal
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50)

    assert report.total_signals == 1
    assert report.wins == 1
    assert report.losses == 0


def test_backtest_long_loses_when_sl_reached() -> None:
    ohlcv = _ohlcv_falling(120, start=120.0, step=0.5)
    signal = _make_signal(direction="LONG", entry=100.0, stop_loss=95.0, take_profit=110.0)
    generated = False

    def generator(window: pd.DataFrame) -> Signal | None:
        nonlocal generated
        if not generated and len(window) >= 55:
            generated = True
            return signal
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50)

    assert report.total_signals == 1
    assert report.losses == 1
    assert report.wins == 0


def test_backtest_short_wins_when_tp_reached() -> None:
    ohlcv = _ohlcv_falling(120, start=120.0, step=0.5)
    signal = _make_signal(direction="SHORT", entry=100.0, stop_loss=105.0, take_profit=90.0)
    generated = False

    def generator(window: pd.DataFrame) -> Signal | None:
        nonlocal generated
        if not generated and len(window) >= 55:
            generated = True
            return signal
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50)

    assert report.total_signals == 1
    assert report.wins == 1


def test_backtest_drawdown_calculated() -> None:
    rows = []
    price = 100.0
    for i in range(200):
        if i < 70:
            price += 0.5
        elif i < 130:
            price -= 0.8
        else:
            price += 0.3
        rows.append([i * 60000, price, price + 3.0, price - 3.0, price, 1000.0])
    ohlcv = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])

    call_count = 0

    def generator(window: pd.DataFrame) -> Signal | None:
        nonlocal call_count
        idx = len(window) - 1
        if idx == 55:
            call_count += 1
            return _make_signal("LONG", entry=130.0, stop_loss=125.0, take_profit=140.0)
        if idx == 100:
            call_count += 1
            return _make_signal("LONG", entry=110.0, stop_loss=105.0, take_profit=120.0)
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50)

    assert report.total_signals >= 1
    assert report.max_drawdown >= Decimal("0")


def test_backtest_empty_when_no_signals() -> None:
    ohlcv = _ohlcv_rising(120)

    def generator(window: pd.DataFrame) -> Signal | None:
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50)

    assert report.total_signals == 0
    assert report.winrate == Decimal("0")
    assert report.max_drawdown == Decimal("0")


def test_backtest_expired_when_max_bars_exceeded() -> None:
    rows = []
    for i in range(200):
        rows.append([i * 60000, 100.0, 101.0, 99.0, 100.0, 1000.0])
    ohlcv = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])

    signal = _make_signal("LONG", entry=100.0, stop_loss=80.0, take_profit=150.0)
    generated = False

    def generator(window: pd.DataFrame) -> Signal | None:
        nonlocal generated
        if not generated and len(window) >= 55:
            generated = True
            return signal
        return None

    engine = BacktestingEngine()
    report = engine.run_on_ohlcv(ohlcv, generator, warmup=50, max_bars_in_trade=30)

    assert report.total_signals == 1
    assert report.expired == 1
