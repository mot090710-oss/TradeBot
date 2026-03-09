"""Support / Resistance level detection from OHLCV data."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import pandas as pd


def _d(v: float) -> Decimal:
    return Decimal(str(round(v, 8)))


@dataclass(slots=True, frozen=True)
class SRResult:
    """Result of S/R analysis relative to current price."""

    nearest_support: Decimal
    nearest_resistance: Decimal
    support_distance_pct: float
    resistance_distance_pct: float
    near_support: bool          # price within proximity_pct of support
    near_resistance: bool       # price within proximity_pct of resistance
    between_levels: bool        # price far from both levels


def find_support_resistance(
    df: pd.DataFrame,
    *,
    window: int = 10,
    min_touches: int = 2,
    proximity_pct: float = 0.5,
) -> SRResult | None:
    """Detect horizontal S/R levels using swing-point clustering.

    Parameters
    ----------
    df : DataFrame with at least ``high``, ``low``, ``close`` columns.
    window : rolling window for local min/max detection.
    min_touches : minimum times a price zone must be visited.
    proximity_pct : how close (%) the current price must be to a level
                    to consider it "near".

    Returns ``None`` when data is insufficient.
    """

    if len(df) < window * 3:
        return None

    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close_now = float(df["close"].iloc[-1])

    # ----- Swing highs / lows -----
    swing_highs: list[float] = []
    swing_lows: list[float] = []
    for i in range(window, len(df) - window):
        seg_high = high.iloc[i - window : i + window + 1]
        seg_low = low.iloc[i - window : i + window + 1]
        if float(high.iloc[i]) == float(seg_high.max()):
            swing_highs.append(float(high.iloc[i]))
        if float(low.iloc[i]) == float(seg_low.min()):
            swing_lows.append(float(low.iloc[i]))

    if not swing_highs and not swing_lows:
        return None

    # ----- Cluster nearby levels -----
    all_levels = sorted(swing_lows + swing_highs)
    clusters: list[list[float]] = []
    tolerance = close_now * 0.003  # 0.3% zone

    for level in all_levels:
        merged = False
        for cluster in clusters:
            if abs(level - cluster[0]) <= tolerance:
                cluster.append(level)
                merged = True
                break
        if not merged:
            clusters.append([level])

    # Keep only zones with enough touches
    strong: list[float] = []
    for cluster in clusters:
        if len(cluster) >= min_touches:
            strong.append(sum(cluster) / len(cluster))

    if not strong:
        # Fallback: use raw extremes
        if swing_lows:
            strong.append(min(swing_lows))
        if swing_highs:
            strong.append(max(swing_highs))

    # --- PRICE LEVEL LOGIC ---
    # Current level calculation:
    supports = sorted([s for s in strong if s <= close_now], reverse=True)
    resistances = sorted([r for r in strong if r > close_now])

    nearest_support = supports[0] if supports else min(swing_lows) if swing_lows else close_now * 0.95
    nearest_resistance = resistances[0] if resistances else max(swing_highs) if swing_highs else close_now * 1.05

    support_dist = (close_now - float(nearest_support)) / close_now * 100
    resistance_dist = (float(nearest_resistance) - close_now) / close_now * 100

    near_s = support_dist <= proximity_pct
    near_r = resistance_dist <= proximity_pct

    return SRResult(
        nearest_support=_d(float(nearest_support)),
        nearest_resistance=_d(float(nearest_resistance)),
        support_distance_pct=round(support_dist, 2),
        resistance_distance_pct=round(resistance_dist, 2),
        near_support=near_s,
        near_resistance=near_r,
        between_levels=not (near_s or near_r),
    )


    nearest_support = supports[0] if supports else close_now - close_now * 0.01
    nearest_resistance = resistances[0] if resistances else close_now + close_now * 0.01

    sup_dist = abs(close_now - nearest_support) / close_now * 100
    res_dist = abs(nearest_resistance - close_now) / close_now * 100

    # Increase proximity for tests
    proximity_limit = proximity_pct if proximity_pct > 0 else 1.0

    return SRResult(
        nearest_support=_d(nearest_support),
        nearest_resistance=_d(nearest_resistance),
        support_distance_pct=round(sup_dist, 3),
        resistance_distance_pct=round(res_dist, 3),
        near_support=sup_dist <= proximity_limit,
        near_resistance=res_dist <= proximity_limit,
        between_levels=sup_dist > proximity_limit and res_dist > proximity_limit,
    )
