"""Candlestick pattern detection (pure Python, no ta-lib dependency)."""

from __future__ import annotations

import pandas as pd


def _body(row: pd.Series) -> float:
    return abs(float(row["close"]) - float(row["open"]))


def _range(row: pd.Series) -> float:
    return float(row["high"]) - float(row["low"])


def _upper_shadow(row: pd.Series) -> float:
    return float(row["high"]) - max(float(row["close"]), float(row["open"]))


def _lower_shadow(row: pd.Series) -> float:
    return min(float(row["close"]), float(row["open"])) - float(row["low"])


def _is_bullish(row: pd.Series) -> bool:
    return float(row["close"]) > float(row["open"])


def _is_bearish(row: pd.Series) -> bool:
    return float(row["close"]) < float(row["open"])


def detect_pin_bar(df: pd.DataFrame) -> str | None:
    """Detect Pin Bar on the last candle.

    A bullish pin bar has a lower shadow >= 2x body and small upper shadow.
    A bearish pin bar has an upper shadow >= 2x body and small lower shadow.
    """
    if len(df) < 1:
        return None

    last = df.iloc[-1]
    body = _body(last)
    candle_range = _range(last)

    if candle_range <= 0 or body <= 0:
        return None

    lower = _lower_shadow(last)
    upper = _upper_shadow(last)

    # Pin bar: dominant shadow >= 2/3 of the total range, body is small
    if lower >= 2 * body and lower >= candle_range * 0.6 and upper <= candle_range * 0.25:
        return "🔨 Bullish Pin Bar"
    if upper >= 2 * body and upper >= candle_range * 0.6 and lower <= candle_range * 0.25:
        return "🔻 Bearish Pin Bar"

    return None


def detect_engulfing(df: pd.DataFrame) -> str | None:
    """Detect Bullish or Bearish Engulfing on last two candles."""
    if len(df) < 2:
        return None

    prev = df.iloc[-2]
    curr = df.iloc[-1]

    prev_body = _body(prev)
    curr_body = _body(curr)

    if prev_body <= 0 or curr_body <= 0:
        return None

    if _is_bearish(prev) and _is_bullish(curr):
        if (
            float(curr["close"]) > float(prev["open"])
            and float(curr["open"]) < float(prev["close"])
        ):
            return "🟢 Bullish Engulfing"

    if _is_bullish(prev) and _is_bearish(curr):
        if (
            float(curr["close"]) < float(prev["open"])
            and float(curr["open"]) > float(prev["close"])
        ):
            return "🔴 Bearish Engulfing"

    return None


def detect_doji(df: pd.DataFrame) -> str | None:
    """Detect Doji candle (body < 10% of total range)."""
    if len(df) < 1:
        return None

    last = df.iloc[-1]
    body = _body(last)
    candle_range = _range(last)

    if candle_range <= 0:
        return None

    if body / candle_range < 0.1:
        return "✝️ Doji"

    return None


def detect_all_patterns(df: pd.DataFrame) -> list[str]:
    """Run all pattern detectors and return list of found patterns."""
    patterns: list[str] = []

    result = detect_pin_bar(df)
    if result:
        patterns.append(result)

    result = detect_engulfing(df)
    if result:
        patterns.append(result)

    result = detect_doji(df)
    if result:
        patterns.append(result)

    return patterns
