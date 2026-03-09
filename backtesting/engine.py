"""Backtesting engine with real TP/SL simulation on historical OHLCV data.

Supports both synchronous signal generators (``Callable[[DataFrame], Signal | None]``)
and asynchronous strategies via ``run_with_strategy()`` which wraps the domain
``BaseStrategy.analyze()`` coroutine.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

import pandas as pd

from domain.models.signal import Signal

if TYPE_CHECKING:
    from domain.interfaces.market_provider import MarketDataProvider
    from domain.strategies.base_strategy import BaseStrategy


@dataclass(slots=True)
class TradeResult:
    """Single trade outcome."""

    signal: Signal
    outcome: str  # "WIN" | "LOSS" | "EXPIRED"
    exit_price: Decimal
    exit_bar: int
    pnl_r: Decimal  # profit/loss measured in R (risk units)
    bars_held: int = 0


@dataclass(slots=True)
class BacktestReport:
    """Backtesting summary metrics."""

    total_signals: int
    wins: int
    losses: int
    expired: int
    winrate: Decimal
    avg_rr: Decimal
    max_drawdown: Decimal
    profit_factor: Decimal
    sharpe_ratio: Decimal = Decimal("0")
    expectancy: Decimal = Decimal("0")
    avg_bars_held: Decimal = Decimal("0")
    longest_win_streak: int = 0
    longest_loss_streak: int = 0
    equity_curve: list[Decimal] = field(default_factory=list)
    trades: list[TradeResult] = field(default_factory=list)

    def summary_text(self) -> str:
        """Return a human-readable performance summary (Telegram / console)."""
        lines = [
            "📊 <b>Результаты бэктеста</b>",
            f"Сделок: {self.total_signals}",
            f"✅ Win: {self.wins}  |  ❌ Loss: {self.losses}  |  ⏳ Expired: {self.expired}",
            f"Win Rate: {self.winrate}%",
            f"Avg R/R: {self.avg_rr}R",
            f"Profit Factor: {self.profit_factor}",
            f"Sharpe Ratio: {self.sharpe_ratio}",
            f"Expectancy: {self.expectancy}R",
            f"Max Drawdown: {self.max_drawdown}R",
            f"Avg Bars Held: {self.avg_bars_held}",
            f"Win Streak: {self.longest_win_streak}  |  Loss Streak: {self.longest_loss_streak}",
        ]
        return "\n".join(lines)



class BacktestingEngine:
    """Runs strategy callbacks on OHLCV slices and simulates TP/SL outcomes."""

    def run_on_ohlcv(
        self,
        ohlcv: pd.DataFrame,
        signal_generator: Callable[[pd.DataFrame], Signal | None],
        warmup: int = 50,
        max_bars_in_trade: int = 100,
    ) -> BacktestReport:
        trade_results: list[TradeResult] = []
        if len(ohlcv) <= warmup:
            return self._empty_report()

        in_trade = False
        current_signal: Signal | None = None
        entry_bar = 0
        bars_held = 0

        for idx in range(warmup, len(ohlcv)):
            if in_trade and current_signal is not None:
                row = ohlcv.iloc[idx]
                high = Decimal(str(float(row["high"])))
                low = Decimal(str(float(row["low"])))
                close = Decimal(str(float(row["close"])))
                bars_held += 1

                result = self._check_exit(
                    signal=current_signal,
                    high=high,
                    low=low,
                    close=close,
                    bars_held=bars_held,
                    max_bars=max_bars_in_trade,
                    bar_index=idx,
                )
                if result is not None:
                    trade_results.append(result)
                    in_trade = False
                    current_signal = None
                    bars_held = 0
                continue

            window = ohlcv.iloc[: idx + 1]
            signal = signal_generator(window)
            if signal is not None:
                current_signal = signal
                entry_bar = idx
                bars_held = 0
                in_trade = True

        if in_trade and current_signal is not None:
            last_close = Decimal(str(float(ohlcv.iloc[-1]["close"])))
            trade_results.append(
                self._make_expired(current_signal, last_close, len(ohlcv) - 1)
            )

        return self._summarize(trade_results)

    # ------------------------------------------------------------------
    # Async strategy runner — works with real BaseStrategy.analyze()
    # ------------------------------------------------------------------

    async def run_with_strategy(
        self,
        strategy: BaseStrategy,
        market_provider: MarketDataProvider,
        pair: str,
        timeframe: str,
        ohlcv: pd.DataFrame,
        warmup: int = 50,
        max_bars_in_trade: int = 100,
    ) -> BacktestReport:
        """Run a real ``BaseStrategy`` over historical OHLCV bars.

        For each bar after *warmup* the engine creates a
        ``_SliceMarketProvider`` that returns only the data available up to
        that bar, then calls ``strategy.analyze()`` to produce a signal.
        """
        trade_results: list[TradeResult] = []
        if len(ohlcv) <= warmup:
            return self._empty_report()

        in_trade = False
        current_signal: Signal | None = None
        bars_held = 0

        for idx in range(warmup, len(ohlcv)):
            if in_trade and current_signal is not None:
                row = ohlcv.iloc[idx]
                high = Decimal(str(float(row["high"])))
                low = Decimal(str(float(row["low"])))
                close = Decimal(str(float(row["close"])))
                bars_held += 1

                result = self._check_exit(
                    signal=current_signal,
                    high=high,
                    low=low,
                    close=close,
                    bars_held=bars_held,
                    max_bars=max_bars_in_trade,
                    bar_index=idx,
                )
                if result is not None:
                    result.bars_held = bars_held
                    trade_results.append(result)
                    in_trade = False
                    current_signal = None
                    bars_held = 0
                continue

            # Build a slice provider that returns only [0..idx] candles
            slice_provider = _SliceMarketProvider(ohlcv.iloc[: idx + 1])
            try:
                strategy_result = await strategy.analyze(
                    pair=pair,
                    market_provider=slice_provider,
                    timeframe=timeframe,
                )
                sig = Signal(
                    pair=pair,
                    mode=strategy.mode,
                    timeframe=timeframe,
                    direction=strategy_result.direction,
                    entry=strategy_result.entry,
                    stop_loss=strategy_result.stop_loss,
                    take_profit=strategy_result.take_profit,
                    strength="BACKTEST",
                    score=0,
                    risk_reward_ratio=Decimal("2"),
                    reasons=strategy_result.reasons,
                    indicators_snapshot=strategy_result.indicators_snapshot,
                    version="backtest",
                    created_at=datetime.now(tz=timezone.utc),
                )
                current_signal = sig
                bars_held = 0
                in_trade = True
            except Exception:
                # Strategy raised NoSignalError or InsufficientDataError — skip bar
                pass

        if in_trade and current_signal is not None:
            last_close = Decimal(str(float(ohlcv.iloc[-1]["close"])))
            trade_results.append(
                self._make_expired(current_signal, last_close, len(ohlcv) - 1)
            )

        return self._summarize(trade_results)

    def _check_exit(
        self,
        *,
        signal: Signal,
        high: Decimal,
        low: Decimal,
        close: Decimal,
        bars_held: int,
        max_bars: int,
        bar_index: int,
    ) -> TradeResult | None:
        risk = abs(signal.entry - signal.stop_loss)
        if risk <= 0:
            return self._make_expired(signal, close, bar_index)

        if signal.direction == "LONG":
            if low <= signal.stop_loss:
                pnl_r = (signal.stop_loss - signal.entry) / risk
                return TradeResult(
                    signal=signal,
                    outcome="LOSS",
                    exit_price=signal.stop_loss,
                    exit_bar=bar_index,
                    pnl_r=pnl_r.quantize(Decimal("0.01")),
                )
            if high >= signal.take_profit:
                pnl_r = (signal.take_profit - signal.entry) / risk
                return TradeResult(
                    signal=signal,
                    outcome="WIN",
                    exit_price=signal.take_profit,
                    exit_bar=bar_index,
                    pnl_r=pnl_r.quantize(Decimal("0.01")),
                )
        else:
            if high >= signal.stop_loss:
                pnl_r = (signal.entry - signal.stop_loss) / risk
                return TradeResult(
                    signal=signal,
                    outcome="LOSS",
                    exit_price=signal.stop_loss,
                    exit_bar=bar_index,
                    pnl_r=pnl_r.quantize(Decimal("0.01")),
                )
            if low <= signal.take_profit:
                pnl_r = (signal.entry - signal.take_profit) / risk
                return TradeResult(
                    signal=signal,
                    outcome="WIN",
                    exit_price=signal.take_profit,
                    exit_bar=bar_index,
                    pnl_r=pnl_r.quantize(Decimal("0.01")),
                )

        if bars_held >= max_bars:
            return self._make_expired(signal, close, bar_index)

        return None

    @staticmethod
    def _make_expired(signal: Signal, close: Decimal, bar_index: int) -> TradeResult:
        risk = abs(signal.entry - signal.stop_loss)
        if risk <= 0:
            pnl_r = Decimal("0")
        elif signal.direction == "LONG":
            pnl_r = ((close - signal.entry) / risk).quantize(Decimal("0.01"))
        else:
            pnl_r = ((signal.entry - close) / risk).quantize(Decimal("0.01"))
        return TradeResult(
            signal=signal,
            outcome="EXPIRED",
            exit_price=close,
            exit_bar=bar_index,
            pnl_r=pnl_r,
        )

    def _summarize(self, trades: list[TradeResult]) -> BacktestReport:
        if not trades:
            return self._empty_report()

        wins = sum(1 for t in trades if t.outcome == "WIN")
        losses = sum(1 for t in trades if t.outcome == "LOSS")
        expired = sum(1 for t in trades if t.outcome == "EXPIRED")
        total = len(trades)
        winrate = (Decimal(wins) / Decimal(total) * Decimal("100")).quantize(
            Decimal("0.01")
        )
        rr_sum = sum(t.pnl_r for t in trades)
        avg_rr = (rr_sum / Decimal(total)).quantize(Decimal("0.01"))

        gross_profit = sum(t.pnl_r for t in trades if t.pnl_r > 0)
        gross_loss = abs(sum(t.pnl_r for t in trades if t.pnl_r < 0))
        profit_factor = (
            (gross_profit / gross_loss).quantize(Decimal("0.01"))
            if gross_loss > 0
            else Decimal("999.99")
        )

        max_drawdown = self._calc_max_drawdown(trades)
        equity_curve = self._build_equity_curve(trades)
        sharpe = self._calc_sharpe(trades)

        # Expectancy = (winrate * avg_win) - (lossrate * avg_loss)
        avg_win = (gross_profit / Decimal(wins)).quantize(Decimal("0.01")) if wins > 0 else Decimal("0")
        avg_loss_val = (gross_loss / Decimal(max(losses, 1))).quantize(Decimal("0.01"))
        wr_dec = Decimal(wins) / Decimal(total)
        lr_dec = Decimal(1) - wr_dec
        expectancy = (wr_dec * avg_win - lr_dec * avg_loss_val).quantize(Decimal("0.01"))

        return BacktestReport(
            total_signals=total,
            wins=wins,
            losses=losses,
            expired=expired,
            winrate=winrate,
            avg_rr=avg_rr,
            max_drawdown=max_drawdown,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe,
            expectancy=expectancy,
            avg_bars_held=self._calc_avg_bars(trades),
            longest_win_streak=self._calc_streak(trades, "WIN"),
            longest_loss_streak=self._calc_streak(trades, "LOSS"),
            equity_curve=equity_curve,
            trades=trades,
        )

    @staticmethod
    def _calc_avg_bars(trades: list[TradeResult]) -> Decimal:
        if not trades:
            return Decimal("0")
        total_bars = sum(t.bars_held for t in trades)
        return (Decimal(total_bars) / Decimal(len(trades))).quantize(Decimal("0.1"))

    @staticmethod
    def _calc_streak(trades: list[TradeResult], outcome: str) -> int:
        best = 0
        current = 0
        for t in trades:
            if t.outcome == outcome:
                current += 1
                best = max(best, current)
            else:
                current = 0
        return best

    @staticmethod
    def _build_equity_curve(trades: list[TradeResult]) -> list[Decimal]:
        curve: list[Decimal] = []
        equity = Decimal("0")
        for t in trades:
            equity += t.pnl_r
            curve.append(equity.quantize(Decimal("0.01")))
        return curve

    @staticmethod
    def _calc_sharpe(trades: list[TradeResult], risk_free: float = 0.0) -> Decimal:
        """Annualized Sharpe ratio approximation from per-trade R returns."""
        if len(trades) < 2:
            return Decimal("0")
        returns = [float(t.pnl_r) for t in trades]
        mean_r = sum(returns) / len(returns)
        variance = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
        std_r = math.sqrt(variance) if variance > 0 else 0.0
        if std_r == 0:
            return Decimal("0")
        sharpe = (mean_r - risk_free) / std_r
        return Decimal(str(round(sharpe, 2)))

    @staticmethod
    def _calc_max_drawdown(trades: list[TradeResult]) -> Decimal:
        equity = Decimal("0")
        peak = Decimal("0")
        max_dd = Decimal("0")
        for t in trades:
            equity += t.pnl_r
            if equity > peak:
                peak = equity
            dd = peak - equity
            if dd > max_dd:
                max_dd = dd
        return max_dd.quantize(Decimal("0.01"))

    @staticmethod
    def _empty_report() -> BacktestReport:
        return BacktestReport(
            total_signals=0,
            wins=0,
            losses=0,
            expired=0,
            winrate=Decimal("0"),
            avg_rr=Decimal("0"),
            max_drawdown=Decimal("0"),
            profit_factor=Decimal("0"),
        )


# ------------------------------------------------------------------
# Helper: fake market provider for backtesting slices
# ------------------------------------------------------------------

class _SliceMarketProvider:
    """Minimal ``MarketDataProvider`` that returns a pre-sliced DataFrame.

    Used internally by ``BacktestingEngine.run_with_strategy()`` to feed a
    strategy with only the bars that would have been available at each point
    during a backtest.
    """

    def __init__(self, df: pd.DataFrame) -> None:
        self._df = df

    async def symbol_exists(self, pair: str) -> bool:  # noqa: ARG002
        return True

    async def get_ohlcv(
        self, pair: str, timeframe: str, limit: int = 200  # noqa: ARG002
    ) -> pd.DataFrame:
        return self._df.tail(limit).reset_index(drop=True)

    async def close(self) -> None:
        pass

