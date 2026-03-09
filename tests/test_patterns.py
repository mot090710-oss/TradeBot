"""Tests for candlestick pattern detection."""

from __future__ import annotations

import pandas as pd

from domain.strategies.patterns import (
    detect_all_patterns,
    detect_doji,
    detect_engulfing,
    detect_pin_bar,
)


def _candle(open_: float, high: float, low: float, close: float) -> pd.DataFrame:
    return pd.DataFrame(
        [[0, open_, high, low, close, 100.0]],
        columns=["timestamp", "open", "high", "low", "close", "volume"],
    )


def _two_candles(
    o1: float, h1: float, l1: float, c1: float,
    o2: float, h2: float, l2: float, c2: float,
) -> pd.DataFrame:
    return pd.DataFrame(
        [
            [0, o1, h1, l1, c1, 100.0],
            [1, o2, h2, l2, c2, 100.0],
        ],
        columns=["timestamp", "open", "high", "low", "close", "volume"],
    )


def test_detect_bullish_pin_bar() -> None:
    df = _candle(open_=100.0, high=101.0, low=90.0, close=100.5)
    result = detect_pin_bar(df)
    assert result is not None
    assert "Bullish" in result


def test_detect_bearish_pin_bar() -> None:
    df = _candle(open_=100.0, high=110.0, low=99.0, close=99.5)
    result = detect_pin_bar(df)
    assert result is not None
    assert "Bearish" in result


def test_no_pin_bar_on_regular_candle() -> None:
    df = _candle(open_=100.0, high=102.0, low=98.0, close=101.0)
    result = detect_pin_bar(df)
    assert result is None


def test_detect_bullish_engulfing() -> None:
    df = _two_candles(
        o1=102.0, h1=102.5, l1=99.0, c1=99.5,
        o2=99.0, h2=103.0, l2=98.5, c2=103.0,
    )
    result = detect_engulfing(df)
    assert result is not None
    assert "Bullish" in result


def test_detect_bearish_engulfing() -> None:
    df = _two_candles(
        o1=98.0, h1=101.0, l1=97.5, c1=100.5,
        o2=101.0, h2=101.5, l2=96.0, c2=97.0,
    )
    result = detect_engulfing(df)
    assert result is not None
    assert "Bearish" in result


def test_no_engulfing_on_same_direction() -> None:
    df = _two_candles(
        o1=100.0, h1=102.0, l1=99.0, c1=101.0,
        o2=101.0, h2=103.0, l2=100.5, c2=102.5,
    )
    result = detect_engulfing(df)
    assert result is None


def test_detect_doji() -> None:
    df = _candle(open_=100.0, high=105.0, low=95.0, close=100.1)
    result = detect_doji(df)
    assert result is not None
    assert "Doji" in result


def test_no_doji_on_large_body() -> None:
    df = _candle(open_=100.0, high=106.0, low=95.0, close=105.0)
    result = detect_doji(df)
    assert result is None


def test_detect_all_patterns_returns_list() -> None:
    df = _candle(open_=100.0, high=105.0, low=95.0, close=100.05)
    patterns = detect_all_patterns(df)
    assert isinstance(patterns, list)
    assert any("Doji" in p for p in patterns)
