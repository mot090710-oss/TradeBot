"""BTC correlation filter — checks if BTC trend agrees with signal direction."""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import pandas_ta as ta

from domain.interfaces.market_provider import MarketDataProvider


BTC_PAIR = "BTC/USDT"


@dataclass(slots=True, frozen=True)
class CorrelationResult:
    """BTC trend check result."""

    btc_trend_up: bool
    btc_rsi: float
    agrees_with_direction: bool
    description: str


async def check_btc_correlation(
    market_provider: MarketDataProvider,
    direction: str,
    pair: str,
    timeframe: str = "15m",
    limit: int = 100,
) -> CorrelationResult:
    """Download BTC data and check if its short-term trend agrees with *direction*."""

    # Skip if we are analyzing BTC itself
    if pair.upper().startswith("BTC"):
        return CorrelationResult(True, 50.0, True, "✅ Это график BTC, корреляция не требуется")

    # Check if pair looks like a crypto pair (/USDT, /USDC, /BUSD)
    upper = pair.upper()
    is_crypto = any(upper.endswith(q) for q in ("/USDT", "/USDC", "/BUSD"))
    if not is_crypto:
        return CorrelationResult(True, 50.0, True, "✅ Не крипто-пара, фильтр BTC пропущен")

    df = await market_provider.get_ohlcv(pair=BTC_PAIR, timeframe=timeframe, limit=limit)
    close = df["close"].astype(float)

    sma20 = close.rolling(20).mean()
    ema9 = close.ewm(span=9, adjust=False).mean()
    rsi = ta.rsi(close=close, length=14)

    close_now = float(close.iloc[-1])
    sma_now = float(sma20.iloc[-1]) if not pd.isna(sma20.iloc[-1]) else close_now
    ema_now = float(ema9.iloc[-1]) if not pd.isna(ema9.iloc[-1]) else close_now
    rsi_now = float(rsi.iloc[-1]) if rsi is not None and not pd.isna(rsi.iloc[-1]) else 50.0

    btc_up = close_now > sma_now and ema_now > sma_now
    agrees = (direction == "LONG" and btc_up) or (direction == "SHORT" and not btc_up)

    if agrees:
        desc = f"✅ BTC тренд подтверждает ({('рост' if btc_up else 'падение')})"
    else:
        desc = f"⚠️ BTC тренд противоречит сигналу ({('рост' if btc_up else 'падение')})"

    return CorrelationResult(
        btc_trend_up=btc_up,
        btc_rsi=round(rsi_now, 2),
        agrees_with_direction=agrees,
        description=desc,
    )
