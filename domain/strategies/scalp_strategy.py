"""Scalp strategy implementation (RSI + BB + MACD + volume + trend confirm)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal

import pandas as pd
import pandas_ta as ta

from domain.interfaces.market_provider import MarketDataProvider
from domain.strategies.base_strategy import (
    BaseStrategy,
    InsufficientDataError,
    NoSignalError,
    StrategyResult,
)
from domain.strategies.btc_correlation import CorrelationResult, check_btc_correlation
from domain.strategies.choppiness import ChopResult, calculate_choppiness
from domain.strategies.patterns import detect_all_patterns
from domain.strategies.rsi_divergence import DivergenceResult, detect_rsi_divergence
from domain.strategies.support_resistance import SRResult, find_support_resistance


def _d(value: float | int) -> Decimal:
    return Decimal(str(round(float(value), 8)))


@dataclass
class _Indicators:
    """Computed indicator values for the current bar."""

    close_now: float
    rsi_now: float
    bb_low: float
    bb_mid: float
    bb_high: float
    macd_line: float
    macd_signal: float
    macd_hist_now: float
    macd_hist_prev: float
    atr_now: float
    volume_now: float
    vol_sma_now: float


@dataclass
class _DirectionResult:
    """Chosen trade direction with related flags."""

    direction: str
    bollinger_touch: bool
    rsi_extreme: bool
    macd_reversal: bool
    trend_alignment: bool
    stop_loss: float
    take_profit: float


class ScalpStrategy(BaseStrategy):
    """Scalp signal generation for short-term intervals."""

    mode = "SCALP"
    SUPPORTED_TIMEFRAMES = {"5s", "15s", "30s", "1m", "2m", "3m", "4m", "5m", "15m", "30m"}
    AGGREGATED_TIMEFRAMES = {"2m": 2, "3m": 3, "4m": 4}
    _SECONDS_TIMEFRAMES = {"5s", "15s", "30s"}
    TREND_CONFIRMATION_MAP = {
        "5s": "15m",
        "15s": "15m",
        "30s": "15m",
        "1m": "15m",
        "2m": "15m",
        "3m": "15m",
        "4m": "15m",
        "5m": "15m",
        "15m": "30m",
        "30m": "1h",
    }

    def __init__(self, settings: object | None = None) -> None:
        self._rsi_overbought = getattr(settings, "scalp_rsi_overbought", 70)
        self._rsi_oversold = getattr(settings, "scalp_rsi_oversold", 30)
        self._bb_length = getattr(settings, "scalp_bb_length", 20)
        self._bb_std = getattr(settings, "scalp_bb_std", 2.0)
        self._macd_fast = getattr(settings, "scalp_macd_fast", 12)
        self._macd_slow = getattr(settings, "scalp_macd_slow", 26)
        self._macd_signal = getattr(settings, "scalp_macd_signal", 9)
        # Direction scoring weights
        self._w_signal_base = getattr(settings, "scalp_weight_signal_base", 1)
        self._w_divergence = getattr(settings, "scalp_weight_divergence", 2)
        self._w_sr = getattr(settings, "scalp_weight_sr", 1)
        # SL/TP multipliers
        self._atr_sl_mult = getattr(settings, "scalp_atr_sl_mult", 1.0)
        self._atr_tp_mult = getattr(settings, "scalp_atr_tp_mult", 2.0)

    @staticmethod
    def _find_column(frame: pd.DataFrame, prefix: str) -> str:
        for name in frame.columns:
            if str(name).startswith(prefix):
                return str(name)
        raise InsufficientDataError(f"Не найден индикаторный столбец: {prefix}")

    # ------------------------------------------------------------------
    # Data fetching
    # ------------------------------------------------------------------

    async def _fetch_data(
        self,
        pair: str,
        timeframe: str,
        market_provider: MarketDataProvider,
    ) -> tuple[pd.DataFrame, pd.DataFrame, str]:
        """Fetch OHLCV and trend-confirmation data concurrently."""
        trend_tf = self.TREND_CONFIRMATION_MAP.get(timeframe, "15m")

        async def _main_ohlcv() -> pd.DataFrame:
            if timeframe in self.AGGREGATED_TIMEFRAMES:
                factor = self.AGGREGATED_TIMEFRAMES[timeframe]
                source_rows = (220 * factor) + (factor * 4)
                base_df = await market_provider.get_ohlcv(pair=pair, timeframe="1m", limit=source_rows)
                return self._aggregate_rows(base_df, factor=factor)
            return await market_provider.get_ohlcv(pair=pair, timeframe=timeframe, limit=220)

        df, confirm_df = await asyncio.gather(
            _main_ohlcv(),
            market_provider.get_ohlcv(pair=pair, timeframe=trend_tf, limit=120),
        )
        self._validate(df, confirm_df, timeframe)
        return df, confirm_df, trend_tf

    # ------------------------------------------------------------------
    # Indicator calculation
    # ------------------------------------------------------------------

    def _calculate_indicators(self, df: pd.DataFrame, timeframe: str) -> _Indicators:
        """Compute all technical indicators from OHLCV DataFrame."""
        close = df["close"].astype(float)
        high = df["high"].astype(float)
        low = df["low"].astype(float)
        volume = df["volume"].astype(float)

        rsi = ta.rsi(close=close, length=14)
        bb = ta.bbands(close=close, length=self._bb_length, std=self._bb_std)
        macd = ta.macd(close=close, fast=self._macd_fast, slow=self._macd_slow, signal=self._macd_signal)
        atr = ta.atr(high=high, low=low, close=close, length=14)
        vol_sma = volume.rolling(20).mean()

        if rsi is None or bb is None or macd is None or atr is None:
            raise InsufficientDataError(f"Недостаточно свечей для расчета индикаторов на {timeframe}.")

        bb_low_col = self._find_column(bb, "BBL_")
        bb_mid_col = self._find_column(bb, "BBM_")
        bb_high_col = self._find_column(bb, "BBU_")
        macd_line_col = self._find_column(macd, "MACD_")
        macd_signal_col = self._find_column(macd, "MACDs_")
        macd_hist_col = self._find_column(macd, "MACDh_")

        ind = _Indicators(
            close_now=float(close.iloc[-1]),
            rsi_now=float(rsi.iloc[-1]),
            bb_low=float(bb[bb_low_col].iloc[-1]),
            bb_mid=float(bb[bb_mid_col].iloc[-1]),
            bb_high=float(bb[bb_high_col].iloc[-1]),
            macd_line=float(macd[macd_line_col].iloc[-1]),
            macd_signal=float(macd[macd_signal_col].iloc[-1]),
            macd_hist_now=float(macd[macd_hist_col].iloc[-1]),
            macd_hist_prev=float(macd[macd_hist_col].iloc[-2]),
            atr_now=float(atr.iloc[-1]),
            volume_now=float(volume.iloc[-1]),
            vol_sma_now=float(vol_sma.iloc[-1]),
        )

        if any(
            pd.isna(v)
            for v in [
                ind.rsi_now, ind.bb_low, ind.bb_mid, ind.bb_high,
                ind.macd_line, ind.macd_signal, ind.macd_hist_now,
                ind.macd_hist_prev, ind.atr_now, ind.vol_sma_now,
            ]
        ):
            raise InsufficientDataError(f"Недостаточно свечей для расчета индикаторов на {timeframe}.")
        if ind.atr_now <= 0:
            raise InsufficientDataError("ATR равен нулю, сигнал не может быть построен.")

        return ind

    # ------------------------------------------------------------------
    # Direction determination
    # ------------------------------------------------------------------

    def _determine_direction(
        self,
        ind: _Indicators,
        confirm_df: pd.DataFrame,
        divergence: DivergenceResult,
        sr: SRResult | None,
    ) -> tuple[_DirectionResult, bool, bool]:
        """Score signals and pick direction. Returns (result, sr_long_boost, sr_short_boost)."""
        bb_touch_low = ind.close_now <= ind.bb_low
        bb_touch_high = ind.close_now >= ind.bb_high
        rsi_long = ind.rsi_now < self._rsi_oversold
        rsi_short = ind.rsi_now > self._rsi_overbought
        macd_rev_up = ind.macd_hist_now > ind.macd_hist_prev
        macd_rev_down = ind.macd_hist_now < ind.macd_hist_prev

        w = self._w_signal_base
        long_score = w * sum([bb_touch_low, rsi_long, macd_rev_up])
        short_score = w * sum([bb_touch_high, rsi_short, macd_rev_down])

        if divergence.bullish:
            long_score += self._w_divergence
        if divergence.bearish:
            short_score += self._w_divergence

        sr_long_boost = False
        sr_short_boost = False
        if sr is not None:
            if sr.near_support:
                long_score += self._w_sr
                sr_long_boost = True
            if sr.near_resistance:
                short_score += self._w_sr
                sr_short_boost = True

        if long_score == 0 and short_score == 0:
            raise NoSignalError("Условия для scalp-сигнала не выполнены.")

        confirm_close = confirm_df["close"].astype(float)
        confirm_sma20 = confirm_close.rolling(20).mean()
        trend_up = float(confirm_close.iloc[-1]) > float(confirm_sma20.iloc[-1])

        if long_score > short_score:
            pick_long = True
        elif short_score > long_score:
            pick_long = False
        else:
            # Tie-break: use divergence, then trend
            if divergence.bullish:
                pick_long = True
            elif divergence.bearish:
                pick_long = False
            else:
                pick_long = trend_up

        if pick_long:
            dr = _DirectionResult(
                direction="LONG",
                bollinger_touch=bb_touch_low,
                rsi_extreme=rsi_long,
                macd_reversal=macd_rev_up,
                trend_alignment=trend_up,
                stop_loss=ind.close_now - self._atr_sl_mult * ind.atr_now,
                take_profit=ind.close_now + self._atr_tp_mult * ind.atr_now,
            )
        else:
            dr = _DirectionResult(
                direction="SHORT",
                bollinger_touch=bb_touch_high,
                rsi_extreme=rsi_short,
                macd_reversal=macd_rev_down,
                trend_alignment=not trend_up,
                stop_loss=ind.close_now + self._atr_sl_mult * ind.atr_now,
                take_profit=ind.close_now - self._atr_tp_mult * ind.atr_now,
            )
        return dr, sr_long_boost, sr_short_boost

    # ------------------------------------------------------------------
    # Result builder
    # ------------------------------------------------------------------

    @staticmethod
    def _build_result(
        *,
        pair: str,
        display_tf: str,
        trend_tf: str,
        ind: _Indicators,
        dr: _DirectionResult,
        divergence: DivergenceResult,
        sr: SRResult | None,
        sr_long_boost: bool,
        sr_short_boost: bool,
        chop: ChopResult | None,
        btc_corr: CorrelationResult | None,
        btc_agrees: bool,
        df: pd.DataFrame,
    ) -> StrategyResult:
        """Assemble reasons, conditions, and snapshot into StrategyResult."""
        dir_label = "ВВЕРХ" if dr.direction == "LONG" else "ВНИЗ"
        volume_confirmation = ind.volume_now > ind.vol_sma_now

        reasons: list[str] = [f"Направление сделки: {dir_label}"]
        if dr.bollinger_touch:
            reasons.append("Цена коснулась границы Bollinger Bands")
        if dr.rsi_extreme:
            reasons.append("RSI в экстремальной зоне")
        if dr.macd_reversal:
            reasons.append("MACD histogram подтверждает разворот")
        if volume_confirmation:
            reasons.append("Объем выше среднего")
        if dr.trend_alignment:
            reasons.append(f"Тренд подтвержден на {trend_tf}")
        if divergence.description:
            reasons.append(divergence.description)
        if sr is not None:
            if sr_long_boost and dr.direction == "LONG":
                reasons.append(f"Цена у поддержки ({sr.nearest_support})")
            elif sr_short_boost and dr.direction == "SHORT":
                reasons.append(f"Цена у сопротивления ({sr.nearest_resistance})")
        if chop is not None:
            reasons.append(chop.description)
        if btc_corr is not None:
            reasons.append(btc_corr.description)

        candle_patterns = detect_all_patterns(df)
        reasons.extend(candle_patterns)

        return StrategyResult(
            pair=pair,
            timeframe=display_tf,
            direction=dr.direction,
            entry=_d(ind.close_now),
            stop_loss=_d(dr.stop_loss),
            take_profit=_d(dr.take_profit),
            reasons=reasons,
            conditions={
                "bollinger_touch": dr.bollinger_touch,
                "rsi_extreme": dr.rsi_extreme,
                "macd_reversal": dr.macd_reversal,
                "volume_confirmation": volume_confirmation,
                "trend_alignment_bonus": dr.trend_alignment,
                "rsi_divergence": (divergence.bullish and dr.direction == "LONG") or (divergence.bearish and dr.direction == "SHORT"),
                "sr_confirmation": (sr_long_boost and dr.direction == "LONG") or (sr_short_boost and dr.direction == "SHORT") if sr else False,
                "chop_trending": chop.is_trending if chop else False,
                "btc_correlation": btc_agrees,
            },
            indicators_snapshot={
                "RSI": _d(ind.rsi_now),
                "BB_L": _d(ind.bb_low),
                "BB_M": _d(ind.bb_mid),
                "BB_H": _d(ind.bb_high),
                "MACD": _d(ind.macd_line),
                "MACD_SIGNAL": _d(ind.macd_signal),
                "MACD_HIST": _d(ind.macd_hist_now),
                "VOL": _d(ind.volume_now),
                "VOL_SMA": _d(ind.vol_sma_now),
                "TREND_CONFIRM": "UP" if dr.trend_alignment else "DOWN",
                "TREND_TF": trend_tf,
                "ATR": _d(ind.atr_now),
                "RSI_DIV_BULL": divergence.bullish,
                "RSI_DIV_BEAR": divergence.bearish,
                "CHOP": _d(chop.value) if chop else _d(50),
                "CHOP_PHASE": chop.phase if chop else "neutral",
                "SR_SUPPORT": sr.nearest_support if sr else _d(0),
                "SR_RESISTANCE": sr.nearest_resistance if sr else _d(0),
                "BTC_AGREES": btc_agrees,
            },
            regime_is_flat=chop.is_choppy if chop else False,
        )

    # ------------------------------------------------------------------
    # Pure computation (no IO — testable with raw DataFrames)
    # ------------------------------------------------------------------

    def compute(
        self,
        *,
        pair: str,
        display_tf: str,
        timeframe: str,
        df: pd.DataFrame,
        confirm_df: pd.DataFrame,
        btc_corr: CorrelationResult | None = None,
    ) -> StrategyResult:
        """Pure CPU logic: indicators → direction → result.

        Accepts pre-fetched DataFrames so it can be unit-tested without mocking
        any market provider.
        """
        trend_tf = self.TREND_CONFIRMATION_MAP.get(timeframe, "15m")
        ind = self._calculate_indicators(df, timeframe)

        divergence = detect_rsi_divergence(df, rsi_length=14, lookback=30)
        sr = find_support_resistance(df, window=8, min_touches=2, proximity_pct=0.4)
        chop = calculate_choppiness(df, length=14)

        dr, sr_long_boost, sr_short_boost = self._determine_direction(
            ind, confirm_df, divergence, sr,
        )

        btc_agrees = btc_corr.agrees_with_direction if btc_corr else True

        return self._build_result(
            pair=pair,
            display_tf=display_tf,
            trend_tf=trend_tf,
            ind=ind,
            dr=dr,
            divergence=divergence,
            sr=sr,
            sr_long_boost=sr_long_boost,
            sr_short_boost=sr_short_boost,
            chop=chop,
            btc_corr=btc_corr,
            btc_agrees=btc_agrees,
            df=df,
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
        del feature_flags
        if timeframe is None or timeframe not in self.SUPPORTED_TIMEFRAMES:
            raise InsufficientDataError("Выберите корректный таймфрейм: 5s/15s/30s/1m‑30m.")

        display_tf = timeframe
        if timeframe in self._SECONDS_TIMEFRAMES:
            timeframe = "1m"

        df, confirm_df, trend_tf = await self._fetch_data(pair, timeframe, market_provider)

        btc_corr: CorrelationResult | None = None
        try:
            btc_tf = "15m" if timeframe in {"1m", "2m", "3m", "4m", "5m"} else "1h"
            btc_corr = await check_btc_correlation(
                market_provider, direction="LONG", pair=pair, timeframe=btc_tf,
            )
        except Exception:
            pass  # non-critical

        return self.compute(
            pair=pair,
            display_tf=display_tf,
            timeframe=timeframe,
            df=df,
            confirm_df=confirm_df,
            btc_corr=btc_corr,
        )

    @staticmethod
    def _aggregate_rows(df: pd.DataFrame, factor: int) -> pd.DataFrame:
        """Aggregate 1m candles into 2m/3m/4m candles."""
        if factor <= 1:
            return df.copy(deep=True)
        work = df.copy(deep=True).reset_index(drop=True)
        work["bucket"] = work.index // factor
        aggregated = (
            work.groupby("bucket", as_index=False)
            .agg(
                timestamp=("timestamp", "last"),
                open=("open", "first"),
                high=("high", "max"),
                low=("low", "min"),
                close=("close", "last"),
                volume=("volume", "sum"),
            )
            .tail(220)
            .reset_index(drop=True)
        )
        return aggregated[["timestamp", "open", "high", "low", "close", "volume"]]

    @staticmethod
    def _validate(df: pd.DataFrame, confirm_df: pd.DataFrame, timeframe: str) -> None:
        if len(df) < 60:
            raise InsufficientDataError(f"Недостаточно свечей для расчета индикаторов на {timeframe}.")
        if len(confirm_df) < 30:
            raise InsufficientDataError("Недостаточно свечей для подтверждения тренда.")
