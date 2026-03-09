"""Telegram HTML formatters for signals and indicator snapshots."""

from __future__ import annotations

from datetime import timezone
from decimal import Decimal
from html import escape

from application.use_cases.risk_rules import stop_loss_percent, take_profit_percent
from domain.models.signal import Signal


def _as_decimal(value: Decimal | float | int | str | bool | None) -> Decimal:
    if value is None:
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return Decimal("1") if value else Decimal("0")
    return Decimal(str(value))


def _fmt_price(value: Decimal) -> str:
    abs_value = abs(value)
    if abs_value >= Decimal("1000"):
        places = Decimal("0.01")
    elif abs_value >= Decimal("1"):
        places = Decimal("0.001")
    else:
        places = Decimal("0.0001")
    return f"{value.quantize(places):f}"


def _fmt_pct(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):f}"


def _fmt_rr(value: Decimal) -> str:
    return f"{value.quantize(Decimal('0.01')):f}"


def _fmt_datetime_utc(signal: Signal) -> str:
    ts = signal.created_at.astimezone(timezone.utc)
    return ts.strftime("%Y-%m-%d %H:%M:%S UTC")


def _reasons_block(signal: Signal) -> str:
    reasons = signal.reasons[:6]
    if len(reasons) < 2:
        reasons = reasons + ["Сигнал сформирован по базовым условиям стратегии"]
    return "\n".join([f"• {escape(reason)}" for reason in reasons[:6]])


def format_signal(signal: Signal) -> str:
    """Route formatting by signal mode."""

    if signal.mode == "SWING":
        return format_swing_signal(signal)
    if signal.mode == "FUTURES":
        return format_futures_signal(signal)
    return format_scalp_signal(signal)


def format_swing_signal(signal: Signal) -> str:
    """Strict Swing HTML template."""

    sl_pct = stop_loss_percent(signal.entry, signal.stop_loss)
    tp_pct = take_profit_percent(signal.entry, signal.take_profit)
    return (
        f"<b>🎯 СИГНАЛ (Swing)</b> · <code>{escape(signal.pair)}</code>\n"
        f"<b>📈 Направление:</b> <code>{escape(signal.direction)}</code>\n\n"
        f"<b>🟢 Entry:</b> <code>{_fmt_price(signal.entry)}</code>\n"
        f"<b>🛑 Stop-Loss:</b> <code>{_fmt_price(signal.stop_loss)}</code>  "
        f"(<code>{_fmt_pct(sl_pct)}%</code>)\n"
        f"<b>💰 Take-Profit:</b> <code>{_fmt_price(signal.take_profit)}</code>  "
        f"(<code>{_fmt_pct(tp_pct)}%</code>)\n\n"
        f"<b>⚖️ Risk/Reward:</b> <code>{_fmt_rr(signal.risk_reward_ratio)}</code>\n"
        f"<b>📊 Score:</b> <code>{signal.score}/100</code> · <b>Сила:</b> "
        f"<code>{escape(signal.strength)}</code>\n\n"
        f"<b>🧾 Причины:</b>\n{_reasons_block(signal)}\n\n"
        f"<i>Версия алгоритма: {escape(signal.version)} · {_fmt_datetime_utc(signal)}</i>"
    )


def format_scalp_signal(signal: Signal) -> str:
    """Binary-options signal template: pair, expiration, direction, strength."""

    direction_label = "⬆️ ВВЕРХ" if signal.direction == "LONG" else "⬇️ ВНИЗ"
    level_emoji = {"High": "🟢", "Medium": "🟡", "Low": "🔴"}.get(signal.strength, "⚪")
    level_ru = {"High": "Высокий", "Medium": "Средний", "Low": "Низкий"}.get(
        signal.strength, signal.strength
    )
    return (
        f"<b>⚡ СИГНАЛ</b>\n\n"
        f"💱 Пара: <code>{escape(signal.pair)}</code>\n"
        f"⏱ Экспирация: <code>{escape(signal.timeframe)}</code>\n"
        f"📊 Направление: <b>{direction_label}</b>\n"
        f"{level_emoji} Сила сигнала: <b>{level_ru}</b> ({signal.score}/100)\n\n"
        f"<b>🧾 Факторы:</b>\n{_reasons_block(signal)}\n\n"
        f"<i>⚠️ Не является финансовым советом</i>"
    )


def format_futures_signal(signal: Signal) -> str:
    """Futures (position) signal HTML template."""

    sl_pct = stop_loss_percent(signal.entry, signal.stop_loss)
    tp_pct = take_profit_percent(signal.entry, signal.take_profit)
    return (
        f"<b>📊 СИГНАЛ (Фьючерсы)</b> · <code>{escape(signal.pair)}</code>\n"
        f"<b>📈 Направление:</b> <code>{escape(signal.direction)}</code>\n\n"
        f"<b>🟢 Entry:</b> <code>{_fmt_price(signal.entry)}</code>\n"
        f"<b>🛑 Stop-Loss:</b> <code>{_fmt_price(signal.stop_loss)}</code>  "
        f"(<code>{_fmt_pct(sl_pct)}%</code>)\n"
        f"<b>💰 Take-Profit:</b> <code>{_fmt_price(signal.take_profit)}</code>  "
        f"(<code>{_fmt_pct(tp_pct)}%</code>)\n\n"
        f"<b>⚖️ Risk/Reward:</b> <code>{_fmt_rr(signal.risk_reward_ratio)}</code>\n"
        f"<b>📊 Score:</b> <code>{signal.score}/100</code> · <b>Сила:</b> "
        f"<code>{escape(signal.strength)}</code>\n\n"
        f"<b>🧾 Причины:</b>\n{_reasons_block(signal)}\n\n"
        f"<i>Версия алгоритма: {escape(signal.version)} · {_fmt_datetime_utc(signal)}</i>"
    )


def format_indicator_snapshot(signal: Signal) -> str:
    """Render indicator snapshot by mode."""

    data = signal.indicators_snapshot
    if signal.mode == "SWING":
        return (
            f"<b>📊 Индикаторы (Swing)</b> · <code>{escape(signal.pair)}</code>\n\n"
            f"<b>TF 1M</b>\n"
            f"SMA(20): <code>{_fmt_price(_as_decimal(data.get('SMA20_M')))}</code>\n"
            f"Close: <code>{_fmt_price(_as_decimal(data.get('CLOSE_M')))}</code>\n\n"
            f"<b>TF 4h</b>\n"
            f"ATR(14): <code>{_fmt_price(_as_decimal(data.get('ATR_4H')))}</code>\n"
            f"ADX(14): <code>{_fmt_price(_as_decimal(data.get('ADX_4H')))}</code>\n"
            f"Volume: <code>{_fmt_price(_as_decimal(data.get('VOL_4H')))}</code>\n"
            f"VolSMA(20): <code>{_fmt_price(_as_decimal(data.get('VOL_SMA_4H')))}</code>"
        )

    if signal.mode == "FUTURES":
        weekly_aligned = "✅" if data.get("WEEKLY_ALIGNED") else "❌"
        rsi_ext = "⚠️" if data.get("RSI_EXTREME") else "—"
        return (
            f"<b>📊 Индикаторы (Фьючерсы)</b> · <code>{escape(signal.pair)}</code>\n\n"
            f"<b>TF 1W</b>\n"
            f"SMA(20): <code>{_fmt_price(_as_decimal(data.get('SMA20_W')))}</code>\n"
            f"EMA(21): <code>{_fmt_price(_as_decimal(data.get('EMA21_W')))}</code>\n"
            f"Close: <code>{_fmt_price(_as_decimal(data.get('CLOSE_W')))}</code>\n\n"
            f"<b>TF 1D</b>\n"
            f"SMA(50): <code>{_fmt_price(_as_decimal(data.get('SMA50_D')))}</code>\n"
            f"EMA(21): <code>{_fmt_price(_as_decimal(data.get('EMA21_D')))}</code>\n"
            f"ATR(14): <code>{_fmt_price(_as_decimal(data.get('ATR_D')))}</code>\n"
            f"ADX(14): <code>{_fmt_price(_as_decimal(data.get('ADX_D')))}</code>\n"
            f"RSI(14): <code>{_fmt_price(_as_decimal(data.get('RSI_D')))}</code>\n"
            f"Volume: <code>{_fmt_price(_as_decimal(data.get('VOL_D')))}</code>\n"
            f"VolSMA(20): <code>{_fmt_price(_as_decimal(data.get('VOL_SMA_D')))}</code>\n\n"
            f"Weekly aligned: {weekly_aligned} · RSI extreme: {rsi_ext}"
        )

    trend = escape(str(data.get("TREND_CONFIRM", "N/A")))
    trend_tf = escape(str(data.get("TREND_TF", "N/A")))
    return (
        f"<b>📊 Индикаторы (Scalp)</b> · <code>{escape(signal.pair)}</code> · "
        f"<code>{escape(signal.timeframe)}</code>\n\n"
        f"RSI(14): <code>{_fmt_price(_as_decimal(data.get('RSI')))}</code>\n"
        f"BB Low: <code>{_fmt_price(_as_decimal(data.get('BB_L')))}</code>\n"
        f"BB Mid: <code>{_fmt_price(_as_decimal(data.get('BB_M')))}</code>\n"
        f"BB High: <code>{_fmt_price(_as_decimal(data.get('BB_H')))}</code>\n\n"
        f"MACD: <code>{_fmt_price(_as_decimal(data.get('MACD')))}</code>\n"
        f"Signal: <code>{_fmt_price(_as_decimal(data.get('MACD_SIGNAL')))}</code>\n"
        f"Hist: <code>{_fmt_price(_as_decimal(data.get('MACD_HIST')))}</code>\n\n"
        f"Volume: <code>{_fmt_price(_as_decimal(data.get('VOL')))}</code>\n"
        f"VolSMA(20): <code>{_fmt_price(_as_decimal(data.get('VOL_SMA')))}</code>\n"
        f"Trend(TF+ {trend_tf}): <code>{trend}</code>"
    )
