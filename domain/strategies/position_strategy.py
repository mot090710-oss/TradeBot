"""Position (Futures) strategy — long-term 1D/1W trend analysis for leveraged positions."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd
import pandas_ta as ta

from domain.interfaces.market_provider import MarketDataProvider
from domain.strategies.base_strategy import BaseStrategy, InsufficientDataError, StrategyResult
from domain.strategies.btc_correlation import check_btc_correlation
from domain.strategies.choppiness import ChopResult, calculate_choppiness
from domain.strategies.rsi_divergence import DivergenceResult, detect_rsi_divergence
from domain.strategies.support_resistance import SRResult, find_support_resistance


def _d(value: float | int) -> Decimal:
    return Decimal(str(round(float(value), 8)))


@dataclass
class _PositionIndicators:
    """Computed indicator values for position (futures) analysis."""

    # Weekly frame
    close_w: float
    sma_w: float          # SMA(20) on weekly
    ema_w: float          # EMA(21) on weekly

    # Daily frame
    close_d: float
    sma50_d: float
    ema21_d: float
    atr_d: float          # ATR(14) on daily
    adx_d: float          # ADX(14) on daily
    rsi_d: float          # RSI(14) on daily
    vol_d: float
    vol_sma_d: float

    # Entry from 4h
    entry: float


class PositionStrategy(BaseStrategy):
    """Futures / position signal generation using 1W + 1D + 4h analysis.

    Designed for leveraged perpetual futures with wider stops and longer
    holding periods than Swing.
    """

    mode = "FUTURES"

    def __init__(self, settings: object | None = None) -> None:
        self._atr_sl_mult = getattr(settings, "futures_atr_sl_mult", 2.0)
        self._atr_tp_mult = getattr(settings, "futures_atr_tp_mult", 4.0)
        self._adx_flat_threshold = getattr(settings, "futures_adx_flat_threshold", 20)

    # ------------------------------------------------------------------
    # Data fetching
    # ------------------------------------------------------------------

    async def _fetch_data(
        self, pair: str, market_provider: MarketDataProvider,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """Fetch weekly, daily, and 4h data concurrently."""
        weekly_df, daily_df, h4_df = await asyncio.gather(
            market_provider.get_ohlcv(pair=pair, timeframe="1w", limit=60),
            market_provider.get_ohlcv(pair=pair, timeframe="1d", limit=120),
            market_provider.get_ohlcv(pair=pair, timeframe="4h", limit=160),
        )
        if weekly_df is None or weekly_df.empty or len(weekly_df) < 21:
            raise InsufficientDataError("Недостаточно недельных свечей.")
        if daily_df is None or daily_df.empty or len(daily_df) < 51:
            raise InsufficientDataError("Недостаточно дневных свечей.")
        if h4_df is None or h4_df.empty or len(h4_df) < 30:
            raise InsufficientDataError("Недостаточно 4h свечей.")
        return weekly_df, daily_df, h4_df

    # ------------------------------------------------------------------
    # Indicator calculation
    # ------------------------------------------------------------------

    def _calculate_indicators(
        self,
        weekly_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        h4_df: pd.DataFrame,
    ) -> _PositionIndicators:
        """Compute core indicators from the three timeframes."""
        # Weekly
        w_close = weekly_df["close"].astype(float)
        w_sma20 = w_close.rolling(20).mean()
        w_ema21 = w_close.ewm(span=21, adjust=False).mean()

        # Daily
        d_close = daily_df["close"].astype(float)
        d_high = daily_df["high"].astype(float)
        d_low = daily_df["low"].astype(float)
        d_vol = daily_df["volume"].astype(float)

        d_sma50 = d_close.rolling(50).mean()
        d_ema21 = d_close.ewm(span=21, adjust=False).mean()

        atr_d = ta.atr(high=d_high, low=d_low, close=d_close, length=14)
        adx_df = ta.adx(high=d_high, low=d_low, close=d_close, length=14)
        rsi_d = ta.rsi(close=d_close, length=14)
        vol_sma = d_vol.rolling(20).mean()

        if atr_d is None or adx_df is None or rsi_d is None:
            raise InsufficientDataError("Не удалось рассчитать индикаторы для дневного ТФ.")

        # 4h entry point
        h4_close = h4_df["close"].astype(float)

        ind = _PositionIndicators(
            close_w=float(w_close.iloc[-1]),
            sma_w=float(w_sma20.iloc[-1]),
            ema_w=float(w_ema21.iloc[-1]),
            close_d=float(d_close.iloc[-1]),
            sma50_d=float(d_sma50.iloc[-1]),
            ema21_d=float(d_ema21.iloc[-1]),
            atr_d=float(atr_d.iloc[-1]),
            adx_d=float(adx_df["ADX_14"].iloc[-1]),
            rsi_d=float(rsi_d.iloc[-1]),
            vol_d=float(d_vol.iloc[-1]),
            vol_sma_d=float(vol_sma.iloc[-1]),
            entry=float(h4_close.iloc[-1]),
        )

        if any(pd.isna(v) for v in [ind.sma_w, ind.sma50_d, ind.atr_d, ind.adx_d]) or ind.atr_d <= 0:
            raise InsufficientDataError("Недостаточно данных для расчёта фьючерсных индикаторов.")

        return ind

    # ------------------------------------------------------------------
    # Direction & levels
    # ------------------------------------------------------------------

    def _determine_direction(
        self, ind: _PositionIndicators,
    ) -> tuple[str, float, float, bool, bool, bool]:
        """Pick direction, SL/TP, regime and alignment flags.

        Returns (direction, stop_loss, take_profit, regime_is_flat,
                 weekly_trend_aligned, rsi_extreme).
        """
        # Weekly trend determines overall bias
        weekly_bullish = ind.close_w > ind.sma_w and ind.close_w > ind.ema_w
        weekly_bearish = ind.close_w < ind.sma_w and ind.close_w < ind.ema_w
        direction = "LONG" if weekly_bullish else "SHORT"

        # Daily confirmation
        daily_bullish = ind.close_d > ind.sma50_d and ind.ema21_d > ind.sma50_d
        daily_bearish = ind.close_d < ind.sma50_d and ind.ema21_d < ind.sma50_d
        weekly_aligned = (
            (direction == "LONG" and daily_bullish)
            or (direction == "SHORT" and daily_bearish)
        )

        # RSI extremes flag (overbought/oversold)
        rsi_extreme = ind.rsi_d > 70 or ind.rsi_d < 30

        # SL/TP based on daily ATR (wider than swing due to futures holding time)
        if direction == "LONG":
            stop_loss = ind.entry - self._atr_sl_mult * ind.atr_d
            take_profit = ind.entry + self._atr_tp_mult * ind.atr_d
        else:
            stop_loss = ind.entry + self._atr_sl_mult * ind.atr_d
            take_profit = ind.entry - self._atr_tp_mult * ind.atr_d

        regime_is_flat = ind.adx_d < self._adx_flat_threshold
        return direction, stop_loss, take_profit, regime_is_flat, weekly_aligned, rsi_extreme

    # ------------------------------------------------------------------
    # Reasons & confluence
    # ------------------------------------------------------------------

    def _build_reasons(
        self,
        *,
        direction: str,
        ind: _PositionIndicators,
        weekly_aligned: bool,
        regime_is_flat: bool,
        rsi_extreme: bool,
        daily_df: pd.DataFrame,
    ) -> tuple[list[str], bool, bool, bool, DivergenceResult, SRResult | None, ChopResult | None]:
        """Build reasons list and confluence objects."""
        volume_ok = ind.vol_d > ind.vol_sma_d

        reasons = [
            f"Тренд 1W: close {'>' if direction == 'LONG' else '<'} SMA(20) & EMA(21) → {direction}",
            f"RSI(14) 1D = {ind.rsi_d:.1f}",
            f"ATR(14) 1D = {ind.atr_d:.2f}",
            "Объём выше среднего (1D)" if volume_ok else "Объём ниже среднего (1D)",
        ]

        if regime_is_flat:
            reasons.append("⚠️ ADX < 20: рынок во флэте (1D)")
        else:
            reasons.append("✅ ADX >= 20: трендовый режим (1D)")

        if weekly_aligned:
            reasons.append("✅ Дневной тренд подтверждает недельный")
        else:
            reasons.append("⚠️ Дневной тренд НЕ подтверждает недельный")

        if rsi_extreme:
            if ind.rsi_d > 70:
                reasons.append("⚠️ RSI > 70: зона перекупленности")
            else:
                reasons.append("⚠️ RSI < 30: зона перепроданности")

        # Confluence from daily frame
        divergence = detect_rsi_divergence(daily_df, rsi_length=14, lookback=30)
        if divergence.description:
            reasons.append(divergence.description)
        rsi_div_confirms = (
            (divergence.bullish and direction == "LONG")
            or (divergence.bearish and direction == "SHORT")
        )

        sr = find_support_resistance(daily_df, window=10, min_touches=2, proximity_pct=0.8)
        sr_confirms = False
        if sr is not None:
            if sr.near_support and direction == "LONG":
                reasons.append(f"Цена у поддержки 1D ({sr.nearest_support})")
                sr_confirms = True
            elif sr.near_resistance and direction == "SHORT":
                reasons.append(f"Цена у сопротивления 1D ({sr.nearest_resistance})")
                sr_confirms = True
            elif sr.near_resistance and direction == "LONG":
                reasons.append(f"⚠️ Цена у сопротивления 1D ({sr.nearest_resistance})")
            elif sr.near_support and direction == "SHORT":
                reasons.append(f"⚠️ Цена у поддержки 1D ({sr.nearest_support})")

        chop = calculate_choppiness(daily_df, length=14)
        if chop is not None:
            reasons.append(chop.description)

        return reasons, rsi_div_confirms, sr_confirms, volume_ok, divergence, sr, chop

    # ------------------------------------------------------------------
    # Pure computation (no IO)
    # ------------------------------------------------------------------

    def compute(
        self,
        *,
        pair: str,
        weekly_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        h4_df: pd.DataFrame,
        btc_corr_description: str | None = None,
        btc_agrees: bool = True,
        feature_flags: dict[str, bool] | None = None,
    ) -> StrategyResult:
        """Pure CPU logic: indicators → direction → StrategyResult."""
        flags = feature_flags or {}
        ind = self._calculate_indicators(weekly_df, daily_df, h4_df)
        direction, stop_loss, take_profit, regime_is_flat, weekly_aligned, rsi_extreme = (
            self._determine_direction(ind)
        )

        reasons, rsi_div_confirms, sr_confirms, volume_ok, divergence, sr, chop = self._build_reasons(
            direction=direction,
            ind=ind,
            weekly_aligned=weekly_aligned,
            regime_is_flat=regime_is_flat,
            rsi_extreme=rsi_extreme,
            daily_df=daily_df,
        )

        if btc_corr_description:
            reasons.append(btc_corr_description)

        snapshot: dict[str, Decimal | float | str | int | bool] = {
            "SMA20_W": _d(ind.sma_w),
            "EMA21_W": _d(ind.ema_w),
            "CLOSE_W": _d(ind.close_w),
            "SMA50_D": _d(ind.sma50_d),
            "EMA21_D": _d(ind.ema21_d),
            "ATR_D": _d(ind.atr_d),
            "ADX_D": _d(ind.adx_d),
            "RSI_D": _d(ind.rsi_d),
            "VOL_D": _d(ind.vol_d),
            "VOL_SMA_D": _d(ind.vol_sma_d),
            "WEEKLY_ALIGNED": weekly_aligned,
            "RSI_EXTREME": rsi_extreme,
            "RSI_DIV_BULL": divergence.bullish,
            "RSI_DIV_BEAR": divergence.bearish,
            "CHOP": _d(chop.value) if chop else _d(50),
            "CHOP_PHASE": chop.phase if chop else "neutral",
            "SR_SUPPORT": sr.nearest_support if sr else _d(0),
            "SR_RESISTANCE": sr.nearest_resistance if sr else _d(0),
            "BTC_AGREES": btc_agrees,
        }

        return StrategyResult(
            pair=pair,
            timeframe="1d",
            direction=direction,
            entry=_d(ind.entry),
            stop_loss=_d(stop_loss),
            take_profit=_d(take_profit),
            reasons=reasons,
            conditions={
                "bollinger_touch": True,
                "rsi_extreme": rsi_extreme,
                "macd_reversal": ind.adx_d >= 20,
                "volume_confirmation": volume_ok,
                "trend_alignment_bonus": weekly_aligned,
                "rsi_divergence": rsi_div_confirms,
                "sr_confirmation": sr_confirms,
                "chop_trending": chop.is_trending if chop else False,
                "btc_correlation": btc_agrees,
            },
            indicators_snapshot=snapshot,
            regime_is_flat=regime_is_flat if flags.get("adx_filter", True) else False,
        )

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------

    async def analyze(
        self,
        pair: str,
        market_provider: MarketDataProvider,
        timeframe: str | None = None,
        feature_flags: dict[str, bool] | None = None,
    ) -> StrategyResult:
        """Full pipeline: fetch data → compute → return result."""
        weekly_df, daily_df, h4_df = await self._fetch_data(pair, market_provider)

        btc_corr_description: str | None = None
        btc_agrees = True
        try:
            btc_corr = await check_btc_correlation(pair, market_provider)
            btc_corr_description = btc_corr.description
            btc_agrees = btc_corr.agrees
        except Exception:
            pass

        return self.compute(
            pair=pair,
            weekly_df=weekly_df,
            daily_df=daily_df,
            h4_df=h4_df,
            btc_corr_description=btc_corr_description,
            btc_agrees=btc_agrees,
            feature_flags=feature_flags,
        )
