"""RSI Divergence detection — bullish & bearish."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pandas_ta as ta


@dataclass(slots=True, frozen=True)
class DivergenceResult:
    """Describes any detected RSI divergence."""

    bullish: bool       # price lower-low but RSI higher-low → reversal UP
    bearish: bool       # price higher-high but RSI lower-high → reversal DOWN
    description: str    # human-readable reason


def detect_rsi_divergence(
    df: pd.DataFrame,
    *,
    rsi_length: int = 14,
    lookback: int = 40,
) -> DivergenceResult:
    """Scan last *lookback* bars for classic RSI divergence.

    Returns a ``DivergenceResult`` with flags for bullish/bearish divergence.
    """

    empty = DivergenceResult(bullish=False, bearish=False, description="")

    if len(df) < rsi_length + lookback:
        return empty

    close = df["close"].astype(float)
    low = df["low"].astype(float)
    high = df["high"].astype(float)
    rsi = ta.rsi(close=close, length=rsi_length)
    if rsi is None or rsi.isna().all():
        return empty

    bullish = False
    bearish = False

    # Bullish: price makes lower low, RSI makes higher low
    price_lows_idx = _swing_lows(low.tail(lookback), order=2)
    if len(price_lows_idx) >= 2:
        # Get actual indices relative to the full series
        idx1 = low.tail(lookback).index[price_lows_idx[-2]]
        idx2 = low.tail(lookback).index[price_lows_idx[-1]]
        
        price_ll = float(low.loc[idx2]) < float(low.loc[idx1])
        rsi_hl = float(rsi.loc[idx2]) > float(rsi.loc[idx1])
        if price_ll and rsi_hl:
            bullish = True

    # Bearish: price makes higher high, RSI makes lower high
    price_highs_idx = _swing_highs(high.tail(lookback), order=2)
    if len(price_highs_idx) >= 2:
        idx1 = high.tail(lookback).index[price_highs_idx[-2]]
        idx2 = high.tail(lookback).index[price_highs_idx[-1]]
        
        price_hh = float(high.loc[idx2]) > float(high.loc[idx1])
        rsi_lh = float(rsi.loc[idx2]) < float(rsi.loc[idx1])
        if price_hh and rsi_lh:
            bearish = True

    parts: list[str] = []
    if bullish:
        parts.append("📈 Бычья дивергенция RSI (разворот вверх)")
    if bearish:
        parts.append("📉 Медвежья дивергенция RSI (разворот вниз)")

    return DivergenceResult(
        bullish=bullish,
        bearish=bearish,
        description="; ".join(parts),
    )


def _swing_lows(series: pd.Series, order: int = 2) -> list[int]:
    """Return positional indices of local minima."""

    indices: list[int] = []
    arr = series.values
    for i in range(order, len(arr) - order):
        if all(arr[i] <= arr[i - j] for j in range(1, order + 1)) and all(
            arr[i] <= arr[i + j] for j in range(1, order + 1)
        ):
            indices.append(i)
    return indices


def _swing_highs(series: pd.Series, order: int = 2) -> list[int]:
    """Return positional indices of local maxima."""

    indices: list[int] = []
    arr = series.values
    for i in range(order, len(arr) - order):
        if all(arr[i] >= arr[i - j] for j in range(1, order + 1)) and all(
            arr[i] >= arr[i + j] for j in range(1, order + 1)
        ):
            indices.append(i)
    return indices
