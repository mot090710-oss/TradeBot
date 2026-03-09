"""Background trade monitor — schedules precise checks for scalp expiration."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from decimal import Decimal

from aiogram import Bot

from domain.interfaces.market_provider import MarketDataProvider
from domain.interfaces.repository import SignalRepository


def _fmt_pips(entry: Decimal, close: Decimal, pair: str) -> str:
    """Format price difference as pips for forex / points for others."""
    diff = abs(close - entry)
    if "JPY" in pair.upper():
        pips = diff / Decimal("0.01")
    elif any(c.isalpha() for c in pair[:3]) and any(c.isalpha() for c in pair[3:6]):
        pips = diff / Decimal("0.0001")
    else:
        return str(diff.quantize(Decimal("0.00000001")).normalize())
    return f"{pips.quantize(Decimal('0.1'))} пипс"


class TradeMonitor:
    """Monitors open trades and notifies users about results.

    * **SCALP** — schedules a precise ``asyncio`` timer for each trade so the
      close price is fetched at exactly ``expires_at``, not at a random poll tick.
    * **SWING** — still uses interval-based polling for SL/TP hit detection.
    """

    def __init__(
        self,
        repository: SignalRepository,
        market_provider: MarketDataProvider,
        bot: Bot,
        logger: logging.Logger,
        interval_seconds: int = 30,
        swing_expiry_days: int = 7,
    ) -> None:
        self._repository = repository
        self._market_provider = market_provider
        self._bot = bot
        self._logger = logger
        self._interval = interval_seconds
        self._swing_expiry_days = swing_expiry_days
        self._task: asyncio.Task[None] | None = None
        # Prevent duplicate timers: trade_id → Task
        self._scheduled: dict[int, asyncio.Task[None]] = {}

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run_loop())
        self._logger.info("TradeMonitor started (swing poll=%ds)", self._interval)

    async def stop(self) -> None:
        for t in self._scheduled.values():
            t.cancel()
        self._scheduled.clear()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._logger.info("TradeMonitor stopped")

    # ------------------------------------------------------------------ LOOP
    async def _run_loop(self) -> None:
        while True:
            try:
                await self._check_trades()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._logger.warning("TradeMonitor error: %s", exc)
            await asyncio.sleep(self._interval)

    async def _check_trades(self) -> None:
        trades = await self._repository.get_all_open_trades()
        if not trades:
            return
        for trade in trades:
            try:
                if trade.get("mode") == "SCALP":
                    self._schedule_scalp(trade)
                else:
                    await self._evaluate_swing(trade)
            except Exception as exc:
                self._logger.warning("TradeMonitor skip trade #%s: %s", trade.get("id"), exc)

    # --------------------------------------------------------- SCALP (precise)
    def _schedule_scalp(self, trade: dict) -> None:
        """Schedule a one-shot timer that fires exactly at ``expires_at``."""
        trade_id: int = trade["id"]
        if trade_id in self._scheduled:
            return  # already scheduled

        expires_at_raw = trade.get("expires_at")
        if not expires_at_raw:
            # Legacy trade — close immediately
            self._scheduled[trade_id] = asyncio.create_task(
                self._close_scalp(trade, delay=0)
            )
            return

        expires_at = datetime.fromisoformat(expires_at_raw)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        delay = (expires_at - datetime.now(timezone.utc)).total_seconds()
        if delay < 0:
            delay = 0  # already past — evaluate now

        self._logger.info(
            "Scheduling scalp trade #%s close in %.1fs", trade_id, delay,
        )
        self._scheduled[trade_id] = asyncio.create_task(
            self._close_scalp(trade, delay=delay)
        )

    async def _close_scalp(self, trade: dict, *, delay: float) -> None:
        """Wait exactly ``delay`` seconds, then fetch price and determine result."""
        trade_id: int = trade["id"]
        try:
            if delay > 0:
                await asyncio.sleep(delay)

            pair = trade["pair"]
            direction = trade["direction"]
            entry = Decimal(trade["entry"])
            timeframe = trade.get("timeframe", "")
            score = trade.get("score")
            user_id = trade["user_id"]

            # Fetch the latest 1m candle — retry up to 3 times
            close_price: Decimal | None = None
            for attempt in range(3):
                try:
                    df = await self._market_provider.get_ohlcv(
                        pair=pair, timeframe="1m", limit=1,
                    )
                    close_price = Decimal(str(float(df.iloc[-1]["close"])))
                    break
                except Exception as exc:
                    self._logger.debug(
                        "Trade #%s price fetch attempt %d failed: %s",
                        trade_id, attempt + 1, exc,
                    )
                    await asyncio.sleep(1)

            if close_price is None:
                self._logger.warning(
                    "Trade #%s: could not fetch close price, retrying next cycle",
                    trade_id,
                )
                return  # will be re-scheduled on next poll

            if direction == "LONG":
                won = close_price > entry
            else:
                won = close_price < entry

            status = "WIN" if won else "LOSS"
            diff = close_price - entry if direction == "LONG" else entry - close_price
            risk = abs(entry - Decimal(trade["stop_loss"]))
            pnl_r = (diff / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")

            await self._repository.close_trade(
                trade_id, status, str(close_price), str(pnl_r),
            )
            self._logger.info(
                "Trade #%s closed: %s entry=%s close=%s",
                trade_id, status, entry, close_price,
            )

            pips_str = _fmt_pips(entry, close_price, pair)
            icon = "✅" if won else "❌"
            direction_icon = "⬆" if direction == "LONG" else "⬇"
            result_word = "ПРОФИТ" if won else "УБЫТОК"

            text = (
                f"{icon} <b>РЕЗУЛЬТАТ: {result_word}</b>\n\n"
                f"📊 Пара: <code>{pair}</code>\n"
                f"⏱ Экспирация: <code>{timeframe}</code>\n"
                f"{direction_icon} Направление: <code>{direction}</code>\n\n"
                f"💰 Вход: <code>{entry}</code>\n"
                f"📍 Закрытие: <code>{close_price}</code>\n"
                f"📏 Разница: <code>{pips_str}</code>\n"
            )
            if score is not None:
                text += f"🎯 Сила сигнала: <code>{score}/100</code>\n"

            try:
                await self._bot.send_message(
                    chat_id=user_id, text=text, parse_mode="HTML",
                )
            except Exception as exc:
                self._logger.warning("Failed to notify user %s: %s", user_id, exc)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._logger.warning("_close_scalp trade #%s error: %s", trade_id, exc)
        finally:
            self._scheduled.pop(trade_id, None)

    # ------------------------------------------------------------------ SWING
    async def _evaluate_swing(self, trade: dict) -> None:
        """Check if swing trade hit SL/TP or expired by age."""
        trade_id = trade["id"]
        user_id = trade["user_id"]
        pair = trade["pair"]
        direction = trade["direction"]
        entry = Decimal(trade["entry"])
        stop_loss = Decimal(trade["stop_loss"])
        take_profit = Decimal(trade["take_profit"])
        mode = trade["mode"]
        timeframe = trade.get("timeframe", "")
        score = trade.get("score")
        opened_at = datetime.fromisoformat(trade["opened_at"])

        now = datetime.now(timezone.utc)
        days_open = (now - opened_at.replace(tzinfo=timezone.utc)).total_seconds() / 86400

        if days_open > self._swing_expiry_days:
            await self._expire_trade(trade)
            return

        try:
            df = await self._market_provider.get_ohlcv(pair=pair, timeframe="1m", limit=1)
        except Exception:
            return

        current_price = Decimal(str(float(df.iloc[-1]["close"])))
        risk = abs(entry - stop_loss)
        if risk <= 0:
            return

        status: str | None = None
        if direction == "LONG":
            if current_price <= stop_loss:
                status = "LOSS"
            elif current_price >= take_profit:
                status = "WIN"
        else:
            if current_price >= stop_loss:
                status = "LOSS"
            elif current_price <= take_profit:
                status = "WIN"

        if status is None:
            return

        diff = current_price - entry if direction == "LONG" else entry - current_price
        pnl_r = (diff / risk).quantize(Decimal("0.01"))

        await self._repository.close_trade(trade_id, status, str(current_price), str(pnl_r))

        icon = "✅" if status == "WIN" else "❌"
        direction_icon = "⬆" if direction == "LONG" else "⬇"
        result_word = "ПРОФИТ" if status == "WIN" else "УБЫТОК"
        hit = "TP ✅" if status == "WIN" else "SL ❌"
        pips_str = _fmt_pips(entry, current_price, pair)

        text = (
            f"{icon} <b>РЕЗУЛЬТАТ: {result_word}</b>\n\n"
            f"📊 Пара: <code>{pair}</code>\n"
            f"⏱ Таймфрейм: <code>{timeframe}</code>\n"
            f"{direction_icon} Направление: <code>{direction}</code>\n\n"
            f"💰 Вход: <code>{entry}</code>\n"
            f"📍 Закрытие: <code>{current_price}</code> ({hit})\n"
            f"📏 Разница: <code>{pips_str}</code>\n"
            f"📐 P/L: <code>{pnl_r}R</code>\n"
        )
        if score is not None:
            text += f"🎯 Сила сигнала: <code>{score}/100</code>\n"

        try:
            await self._bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
        except Exception as exc:
            self._logger.warning("Failed to notify user %s: %s", user_id, exc)

    # ---------------------------------------------------------------- EXPIRED
    async def _expire_trade(self, trade: dict) -> None:
        trade_id = trade["id"]
        user_id = trade["user_id"]
        pair = trade["pair"]
        entry = Decimal(trade["entry"])
        direction = trade["direction"]
        timeframe = trade.get("timeframe", "")

        try:
            df = await self._market_provider.get_ohlcv(pair=pair, timeframe="1m", limit=1)
            close_price = Decimal(str(float(df.iloc[-1]["close"])))
        except Exception:
            close_price = entry

        diff = close_price - entry if direction == "LONG" else entry - close_price
        risk = abs(entry - Decimal(trade["stop_loss"]))
        pnl_r = (diff / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
        won = diff > 0
        # Mark as WIN/LOSS even on expiry
        status = "WIN" if won else "LOSS"

        await self._repository.close_trade(trade_id, status, str(close_price), str(pnl_r))

        icon = "✅" if won else "❌"
        result_word = "ПРОФИТ" if won else "УБЫТОК"
        pips_str = _fmt_pips(entry, close_price, pair)

        text = (
            f"⏰ <b>Сделка #{trade_id} истекла: {result_word}</b>\n\n"
            f"📊 Пара: <code>{pair}</code>\n"
            f"⏱ Экспирация: <code>{timeframe}</code>\n"
            f"💰 Вход: <code>{entry}</code>\n"
            f"📍 Закрытие: <code>{close_price}</code>\n"
            f"📏 Разница: <code>{pips_str}</code>\n"
            f"{icon} Результат: <b>{result_word}</b>"
        )

        try:
            await self._bot.send_message(chat_id=user_id, text=text, parse_mode="HTML")
        except Exception as exc:
            self._logger.warning("Failed to notify user %s: %s", user_id, exc)
