"""Swing strategy implementation (multi-TF trend + regime + volume)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd
import pandas_ta as ta

from domain.interfaces.market_errors import MarketProviderError
from domain.interfaces.market_provider import MarketDataProvider
from domain.strategies.base_strategy import BaseStrategy, InsufficientDataError, StrategyResult
from domain.strategies.btc_correlation import check_btc_correlation
from domain.strategies.choppiness import ChopResult, calculate_choppiness
from domain.strategies.patterns import detect_all_patterns
from domain.strategies.rsi_divergence import DivergenceResult, detect_rsi_divergence
from domain.strategies.support_resistance import SRResult, find_support_resistance


def _d(value: float | int) -> Decimal:
    return Decimal(str(round(float(value), 8)))


@dataclass
class _SwingIndicators:
    """Computed indicator values for swing analysis."""

    close_m: float
    sma_m: float
    atr: float
    adx: float
    vol_last: float
    vol_sma_last: float
    entry: float
    daily_close_last: float
    daily_sma50_last: float | None
    daily_ema21_last: float | None


class SwingStrategy(BaseStrategy):
    """Swing signal generation using 1M + 1D trend confirmation and 4h entry context."""

    mode = "SWING"

    def __init__(self, settings: object | None = None) -> None:
        self._atr_sl_mult = getattr(settings, "swing_atr_sl_mult", 1.5)
        self._atr_tp_mult = getattr(settings, "swing_atr_tp_mult", 3.0)
        self._adx_flat_threshold = getattr(settings, "swing_adx_flat_threshold", 20)

    # ------------------------------------------------------------------
    # Data fetching
    # ------------------------------------------------------------------

    async def _fetch_data(
        self, pair: str, market_provider: MarketDataProvider,
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """Fetch monthly, 4h, and daily (1h proxy) data concurrently."""
        monthly_df, h4_df, daily_df = await asyncio.gather(
            self._load_monthly_data(pair=pair, market_provider=market_provider),
            market_provider.get_ohlcv(pair=pair, timeframe="4h", limit=160),
            market_provider.get_ohlcv(pair=pair, timeframe="1h", limit=504),
        )
        self._validate(monthly_df, h4_df)
        return monthly_df, h4_df, daily_df

    # ------------------------------------------------------------------
    # Indicator calculation
    # ------------------------------------------------------------------

    def _calculate_indicators(
        self, monthly_df: pd.DataFrame, h4_df: pd.DataFrame, daily_df: pd.DataFrame,
    ) -> _SwingIndicators:
        """Compute core indicators from the three timeframes."""
        monthly_close = monthly_df["close"].astype(float)
        sma20_m = monthly_close.rolling(20).mean()

        daily_close = daily_df["close"].astype(float)
        daily_sma50 = daily_close.rolling(50).mean()
        daily_ema21 = daily_close.ewm(span=21, adjust=False).mean()

        h4_high = h4_df["high"].astype(float)
        h4_low = h4_df["low"].astype(float)
        h4_close = h4_df["close"].astype(float)
        h4_vol = h4_df["volume"].astype(float)

        atr_14 = ta.atr(high=h4_high, low=h4_low, close=h4_close, length=14)
        adx_df = ta.adx(high=h4_high, low=h4_low, close=h4_close, length=14)
        vol_sma = h4_vol.rolling(20).mean()

        if atr_14 is None or adx_df is None or adx_df.empty:
            raise InsufficientDataError("Не удалось рассчитать ATR/ADX для 4h.")

        ind = _SwingIndicators(
            close_m=float(monthly_close.iloc[-1]),
            sma_m=float(sma20_m.iloc[-1]),
            atr=float(atr_14.iloc[-1]),
            adx=float(adx_df["ADX_14"].iloc[-1]),
            vol_last=float(h4_vol.iloc[-1]),
            vol_sma_last=float(vol_sma.iloc[-1]),
            entry=float(h4_close.iloc[-1]),
            daily_close_last=float(daily_close.iloc[-1]),
            daily_sma50_last=float(daily_sma50.iloc[-1]) if not pd.isna(daily_sma50.iloc[-1]) else None,
            daily_ema21_last=float(daily_ema21.iloc[-1]) if not pd.isna(daily_ema21.iloc[-1]) else None,
        )

        if any(pd.isna(v) for v in [ind.sma_m, ind.atr, ind.adx, ind.vol_sma_last, ind.entry]) or ind.atr <= 0:
            raise InsufficientDataError("Недостаточно свечей для расчета Swing индикаторов.")

        return ind

    # ------------------------------------------------------------------
    # Direction & levels
    # ------------------------------------------------------------------

    def _determine_direction(self, ind: _SwingIndicators) -> tuple[str, float, float, bool, bool]:
        """Pick direction, SL/TP, regime and MTF alignment.

        Returns (direction, stop_loss, take_profit, regime_is_flat, mtf_aligned).
        """
        direction = "LONG" if ind.close_m > ind.sma_m else "SHORT"

        daily_trend_up = (
            ind.daily_sma50_last is not None
            and ind.daily_ema21_last is not None
            and ind.daily_close_last > ind.daily_sma50_last
            and ind.daily_ema21_last > ind.daily_sma50_last
        )
        daily_trend_down = (
            ind.daily_sma50_last is not None
            and ind.daily_ema21_last is not None
            and ind.daily_close_last < ind.daily_sma50_last
            and ind.daily_ema21_last < ind.daily_sma50_last
        )
        mtf_aligned = (
            (direction == "LONG" and daily_trend_up)
            or (direction == "SHORT" and daily_trend_down)
        )

        if direction == "LONG":
            stop_loss = ind.entry - self._atr_sl_mult * ind.atr
            take_profit = ind.entry + self._atr_tp_mult * ind.atr
        else:
            stop_loss = ind.entry + self._atr_sl_mult * ind.atr
            take_profit = ind.entry - self._atr_tp_mult * ind.atr

        regime_is_flat = ind.adx < self._adx_flat_threshold
        return direction, stop_loss, take_profit, regime_is_flat, mtf_aligned

    # ------------------------------------------------------------------
    # Reasons & confluence
    # ------------------------------------------------------------------

    @staticmethod
    def _build_reasons(
        *,
        direction: str,
        ind: _SwingIndicators,
        mtf_aligned: bool,
        regime_is_flat: bool,
        h4_df: pd.DataFrame,
        market_provider: MarketDataProvider,
    ) -> tuple[list[str], bool, bool, bool, DivergenceResult, SRResult | None, ChopResult | None]:
        """Assemble reasons list, confluence flags and confluence objects.

        Returns (reasons, rsi_div_confirms, sr_confirms, volume_ok,
                 divergence, sr, chop).
        """
        volume_ok = ind.vol_last > ind.vol_sma_last

        reasons = [
            f"Тренд 1M: close {'>' if direction == 'LONG' else '<'} SMA(20) -> {direction}",
            f"ATR(14) 4h = {ind.atr:.2f}",
            "Объем выше среднего" if volume_ok else "Объем ниже среднего",
        ]
        if regime_is_flat:
            reasons.append("ADX < 20: рынок во флэте")
        else:
            reasons.append("ADX >= 20: трендовый режим")

        if mtf_aligned:
            reasons.append("✅ Мульти-ТФ: дневной тренд подтверждает направление")
        else:
            reasons.append("⚠️ Мульти-ТФ: дневной тренд НЕ подтверждает направление")

        candle_patterns = detect_all_patterns(h4_df)
        reasons.extend(candle_patterns)

        divergence = detect_rsi_divergence(h4_df, rsi_length=14, lookback=30)
        if divergence.description:
            reasons.append(divergence.description)
        rsi_div_confirms = (
            (divergence.bullish and direction == "LONG")
            or (divergence.bearish and direction == "SHORT")
        )

        sr = find_support_resistance(h4_df, window=10, min_touches=2, proximity_pct=0.8)
        sr_confirms = False
        if sr is not None:
            if sr.near_support and direction == "LONG":
                reasons.append(f"Цена у поддержки ({sr.nearest_support})")
                sr_confirms = True
            elif sr.near_resistance and direction == "SHORT":
                reasons.append(f"Цена у сопротивления ({sr.nearest_resistance})")
                sr_confirms = True
            elif sr.near_resistance and direction == "LONG":
                reasons.append(f"⚠️ Цена близко к сопротивлению ({sr.nearest_resistance})")
            elif sr.near_support and direction == "SHORT":
                reasons.append(f"⚠️ Цена близко к поддержке ({sr.nearest_support})")

        chop = calculate_choppiness(h4_df, length=14)
        if chop is not None:
            reasons.append(chop.description)

        return reasons, rsi_div_confirms, sr_confirms, volume_ok, divergence, sr, chop

    # ------------------------------------------------------------------
    # Pure computation (no IO — testable with raw DataFrames)
    # ------------------------------------------------------------------

    def compute(
        self,
        *,
        pair: str,
        monthly_df: pd.DataFrame,
        h4_df: pd.DataFrame,
        daily_df: pd.DataFrame,
        btc_corr_description: str | None = None,
        btc_agrees: bool = True,
        feature_flags: dict[str, bool] | None = None,
    ) -> StrategyResult:
        """Pure CPU logic: indicators → direction → result.

        Accepts pre-fetched DataFrames so it can be unit-tested without mocking
        any market provider.
        """
        flags = feature_flags or {}
        ind = self._calculate_indicators(monthly_df, h4_df, daily_df)
        direction, stop_loss, take_profit, regime_is_flat, mtf_aligned = self._determine_direction(ind)

        reasons, rsi_div_confirms, sr_confirms, volume_ok, divergence, sr, chop = self._build_reasons(
            direction=direction,
            ind=ind,
            mtf_aligned=mtf_aligned,
            regime_is_flat=regime_is_flat,
            h4_df=h4_df,
            market_provider=None,  # type: ignore[arg-type]  # unused in sync logic
        )

        if btc_corr_description:
            reasons.append(btc_corr_description)

        snapshot: dict[str, Decimal | float | str | int | bool] = {
            "SMA20_M": _d(ind.sma_m),
            "CLOSE_M": _d(ind.close_m),
            "ATR_4H": _d(ind.atr),
            "ADX_4H": _d(ind.adx),
            "VOL_4H": _d(ind.vol_last),
            "VOL_SMA_4H": _d(ind.vol_sma_last),
            "MTF_ALIGNED": mtf_aligned,
            "RSI_DIV_BULL": divergence.bullish,
            "RSI_DIV_BEAR": divergence.bearish,
            "CHOP": _d(chop.value) if chop else _d(50),
            "CHOP_PHASE": chop.phase if chop else "neutral",
            "SR_SUPPORT": sr.nearest_support if sr else _d(0),
            "SR_RESISTANCE": sr.nearest_resistance if sr else _d(0),
            "BTC_AGREES": btc_agrees,
        }
        if ind.daily_sma50_last is not None:
            snapshot["DAILY_SMA50"] = _d(ind.daily_sma50_last)
        if ind.daily_ema21_last is not None:
            snapshot["DAILY_EMA21"] = _d(ind.daily_ema21_last)

        return StrategyResult(
            pair=pair,
            timeframe="4h",
            direction=direction,
            entry=_d(ind.entry),
            stop_loss=_d(stop_loss),
            take_profit=_d(take_profit),
            reasons=reasons,
            conditions={
                "bollinger_touch": True,
                "rsi_extreme": ind.atr > 0,
                "macd_reversal": ind.adx >= 20,
                "volume_confirmation": volume_ok,
                "trend_alignment_bonus": mtf_aligned,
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
        monthly_df, h4_df, daily_df = await self._fetch_data(pair, market_provider)

        btc_corr_description: str | None = None
        btc_agrees = True
        try:
            btc_corr = await check_btc_correlation(
                market_provider, direction="LONG", pair=pair, timeframe="4h",
            )
            btc_agrees = btc_corr.agrees_with_direction
            btc_corr_description = btc_corr.description
        except Exception:
            pass

        return self.compute(
            pair=pair,
            monthly_df=monthly_df,
            h4_df=h4_df,
            daily_df=daily_df,
            btc_corr_description=btc_corr_description,
            btc_agrees=btc_agrees,
            feature_flags=feature_flags,
        )

    @staticmethod
    async def _load_monthly_data(
        pair: str,
        market_provider: MarketDataProvider,
    ) -> pd.DataFrame:
        """Fetch monthly candles with 1w fallback aggregation for exchanges without 1M."""
        try:
            return await market_provider.get_ohlcv(pair=pair, timeframe="1M", limit=80)
        except MarketProviderError:
            weekly_df = await market_provider.get_ohlcv(pair=pair, timeframe="1w", limit=360)
            work = weekly_df.copy(deep=True).reset_index(drop=True)
            work["bucket"] = work.index // 4
            monthly = (
                work.groupby("bucket", as_index=False)
                .agg(
                    timestamp=("timestamp", "last"),
                    open=("open", "first"),
                    high=("high", "max"),
                    low=("low", "min"),
                    close=("close", "last"),
                    volume=("volume", "sum"),
                )
                .tail(80)
                .reset_index(drop=True)
            )
            return monthly[["timestamp", "open", "high", "low", "close", "volume"]]

    @staticmethod
    def _validate(monthly_df: pd.DataFrame, h4_df: pd.DataFrame) -> None:
        if len(monthly_df) < 20:
            raise InsufficientDataError("Недостаточно свечей для SMA(20) на 1M.")
        if len(h4_df) < 40:
            raise InsufficientDataError("Недостаточно свечей для ATR/ADX/Volume на 4h.")
