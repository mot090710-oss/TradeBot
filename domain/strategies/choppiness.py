"""Choppiness Index — determines trending vs choppy market phase."""

from __future__ import annotations

from dataclasses import dataclass
from math import log10

import pandas as pd


@dataclass(slots=True, frozen=True)
class ChopResult:
    """Choppiness Index result."""

    value: float            # 0..100
    is_choppy: bool         # True when market is ranging (>61.8)
    is_trending: bool       # True when market is strongly trending (<38.2)
    phase: str              # "trending" | "choppy" | "neutral"
    description: str


def calculate_choppiness(
    df: pd.DataFrame,
    *,
    length: int = 14,
    choppy_threshold: float = 61.8,
    trending_threshold: float = 38.2,
) -> ChopResult | None:
    """Calculate Choppiness Index over the last *length* bars.

    Formula:  CHOP = 100 * LOG10( SUM(ATR,length) / (HH - LL) ) / LOG10(length)

    Values near 100 → choppy, near 0 → trending.
    """

    if len(df) < length + 1:
        return None

    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    # True Range
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)

    atr_sum = float(tr.iloc[-length:].sum())
    hh = float(high.iloc[-length:].max())
    ll = float(low.iloc[-length:].min())

    range_val = hh - ll
    if range_val <= 0 or atr_sum <= 0:
        return None

    chop = 100.0 * log10(atr_sum / range_val) / log10(length)
    chop = max(0.0, min(100.0, chop))

    is_choppy = chop > choppy_threshold
    is_trending = chop < trending_threshold

    if is_trending:
        phase = "trending"
        desc = f"🚀 Рынок в импульсе (CHOP={chop:.1f})"
    elif is_choppy:
        phase = "choppy"
        desc = f"🔄 Рынок в боковике (CHOP={chop:.1f})"
    else:
        phase = "neutral"
        desc = f"➡️ Рынок в переходной фазе (CHOP={chop:.1f})"

    return ChopResult(
        value=round(chop, 2),
        is_choppy=is_choppy,
        is_trending=is_trending,
        phase=phase,
        description=desc,
    )
