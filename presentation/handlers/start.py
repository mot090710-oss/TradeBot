"""Start/help handlers and shared post-signal actions."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from application.use_cases.generate_scalp_signal import GenerateScalpSignalUseCase
from application.use_cases.generate_futures_signal import GenerateFuturesSignalUseCase
from application.use_cases.generate_swing_signal import GenerateSwingSignalUseCase
from core.metrics import MetricsCollector
from domain.interfaces.market_provider import MarketDataProvider
from domain.interfaces.repository import SignalRepository
from domain.models.signal import Signal
from infrastructure.chart.chart_generator import generate_signal_chart
from presentation.catalog.instruments import is_weekend_utc
from presentation.formatters.signal_formatter import (
    format_indicator_snapshot,
    format_signal,
)
from presentation.fsm.states import SignalFlow
from presentation.handlers.callback_utils import safe_callback_answer
from presentation.handlers.progress import show_analysis_progress
from presentation.keyboards.inline import scalp_signal_actions_keyboard, signal_actions_keyboard, signal_config_keyboard
from presentation.keyboards.reply import (
    BTN_HELP,
    BTN_SCALP,
    BTN_SEARCH,
    BTN_SWING,
    main_menu_keyboard,
)

router = Router(name="start-router")


def _welcome_text() -> str:
    return (
        "<b>Trade-Oracle Bot</b> готов к работе.\n\n"
        "Выберите режим:\n"
        "• <b>📈 Долгосрок (Свинг)</b> — крипто, форекс, акции, индексы,\n"
        "  металлы, энергоресурсы, сельхозтовары\n"
        "• <b>⚡ Краткосрок (Скальпинг)</b> — валютные пары + экспирация\n"
        "• <b>🔍 Поиск актива</b> — информация, цена, новости\n\n"
        "Порядок работы:\n"
        "• Долгосрок: рынок → актив → анализ\n"
        "• Краткосрок: валютная пара → экспирация → анализ\n"
        "• Поиск: введите тикер → карточка актива"
    )


def _help_text() -> str:
    return (
        "<b>Помощь</b>\n\n"
        "1) Выберите режим: Долгосрок или Краткосрок.\n"
        "2) В Долгосроке выберите рынок и актив (свинг, фьючерсы, товары).\n"
        "3) В Краткосроке выберите валютную пару и экспирацию (1m/2m/3m/4m/5m/15m/30m).\n"
        "4) Перед расчётом можно выбрать целевой R/R (1:2 / 1:3 / 1:4) и размер позиции.\n"
        "5) В сигнале:\n"
        "• <b>SL/TP</b> — защитный стоп и цель\n"
        "• <b>Score</b> — уверенность модели 0..100\n"
        "• <b>R/R</b> — отношение прибыль/риск\n\n"
        "<b>🔍 Поиск актива</b>\n"
        "Нажмите <i>🔍 Поиск актива</i> или /search и введите тикер\n"
        "(BTC, gold, EUR/USD, tesla и т.д.) — бот покажет цену,\n"
        "новости, сентимент и кнопки для быстрого анализа.\n\n"
        "<i>Важно: это аналитический инструмент, не финансовый совет.</i>"
    )


def _read_decimal(raw: object | None) -> Decimal | None:
    if raw is None:
        return None
    try:
        return Decimal(str(raw))
    except (InvalidOperation, TypeError):
        return None


def _signal_config_text(
    *,
    mode: str,
    pair: str,
    timeframe: str | None,
    rr_target: int,
    position_size: Decimal | None,
) -> str:
    mode_title = {"SWING": "Swing", "FUTURES": "Долгосрок (Фьючерсы)", "SCALP": "Scalp"}.get(mode, mode)
    tf_line = f"\n• Экспирация: <code>{timeframe}</code>" if timeframe else ""
    position_line = (
        f"\n• Размер позиции: <code>{position_size.quantize(Decimal('0.01'))}</code> USDT"
        if position_size is not None
        else "\n• Размер позиции: <code>не задан</code>"
    )
    return (
        f"<b>Настройка сигнала ({mode_title})</b>\n"
        f"• Пара: <code>{pair}</code>{tf_line}\n"
        f"• Целевой R/R: <code>1:{rr_target}</code>{position_line}\n\n"
        "Выберите R/R или введите размер позиции, затем нажмите <b>Получить сигнал</b>."
    )


@router.message(CommandStart())
async def start_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(_welcome_text(), reply_markup=main_menu_keyboard())


@router.message(Command("help"))
@router.message(F.text == BTN_HELP)
async def help_handler(message: Message) -> None:
    await message.answer(_help_text(), reply_markup=main_menu_keyboard())


@router.message(Command("metrics"))
async def metrics_handler(message: Message, metrics: MetricsCollector) -> None:
    snapshot = await metrics.snapshot()
    await message.answer(
        (
            "<b>Metrics</b>\n"
            f"requests: <code>{snapshot.total_requests}</code>\n"
            f"generated: <code>{snapshot.signal_generations}</code>\n"
            f"exchange: <code>{snapshot.exchange_requests}</code>\n"
            f"errors: <code>{snapshot.errors}</code>\n"
            f"avg_latency_ms: <code>{snapshot.avg_signal_latency_ms:.2f}</code>\n"
            f"error_rate: <code>{snapshot.error_rate:.4f}</code>"
        )
    )


@router.callback_query(F.data == "act:menu")
async def action_menu_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await callback.message.answer("Выберите режим из меню.", reply_markup=main_menu_keyboard())


@router.callback_query(F.data == "act:indicators")
async def action_indicators_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    signal_payload = data.get("signal")
    if not signal_payload:
        await safe_callback_answer(callback, "Сначала получите сигнал.", show_alert=True)
        return

    signal = Signal.from_dict(signal_payload)
    await callback.message.answer(format_indicator_snapshot(signal))


@router.callback_query(F.data == "act:save")
async def action_save_handler(
    callback: CallbackQuery,
    state: FSMContext,
    repository: SignalRepository,
) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    signal_payload = data.get("signal")
    if not signal_payload:
        await safe_callback_answer(callback, "Сначала получите сигнал.", show_alert=True)
        return

    signal = Signal.from_dict(signal_payload)
    user_id = callback.from_user.id
    await repository.save_signal(user_id=user_id, signal=signal)
    await callback.message.answer("✅ Сигнал сохранён в историю.")


@router.callback_query(F.data == "act:chart")
async def action_chart_handler(
    callback: CallbackQuery,
    state: FSMContext,
    market_provider: MarketDataProvider,
) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    signal_payload = data.get("signal")
    if not signal_payload:
        await safe_callback_answer(callback, "Сначала получите сигнал.", show_alert=True)
        return

    signal = Signal.from_dict(signal_payload)
    try:
        raw_tf = signal.timeframe or "4h"
        # Seconds-based expirations (5s, 15s, 30s) use 1m candles for the chart
        timeframe = "1m" if raw_tf.endswith("s") else raw_tf
        limit = 60 if timeframe == "1m" else 80
        df = await market_provider.get_ohlcv(pair=signal.pair, timeframe=timeframe, limit=limit)
        chart_bytes = generate_signal_chart(
            df,
            pair=signal.pair,
            direction=signal.direction,
            entry=signal.entry,
            stop_loss=signal.stop_loss,
            take_profit=signal.take_profit,
            timeframe=timeframe,
        )
        photo = BufferedInputFile(chart_bytes, filename=f"{signal.pair.replace('/', '_')}_chart.png")
        await callback.message.answer_photo(photo=photo, caption=f"📈 {signal.pair} · {signal.direction} · {timeframe}")
    except Exception:
        await callback.message.answer("⚠️ Не удалось сгенерировать график. Попробуйте позже.")


@router.callback_query(F.data == "act:take_trade")
async def action_take_trade_handler(
    callback: CallbackQuery,
    state: FSMContext,
    repository: SignalRepository,
) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    signal_payload = data.get("signal")
    if not signal_payload:
        await safe_callback_answer(callback, "Сначала получите сигнал.", show_alert=True)
        return

    signal = Signal.from_dict(signal_payload)
    user_id = callback.from_user.id
    try:
        trade_id = await repository.open_trade(user_id=user_id, signal=signal)
        direction_icon = "⬆" if signal.direction == "LONG" else "⬇"
        mode_label = "Скальп" if signal.mode == "SCALP" else "Свинг"

        text = (
            f"🎯 <b>Сделка #{trade_id} открыта!</b>\n\n"
            f"📊 Пара: <code>{signal.pair}</code>\n"
            f"📋 Режим: <code>{mode_label}</code>\n"
            f"⏱ Экспирация: <code>{signal.timeframe}</code>\n"
            f"{direction_icon} Направление: <code>{signal.direction}</code>\n\n"
            f"💰 Вход: <code>{signal.entry}</code>\n"
            f"🛡 SL: <code>{signal.stop_loss}</code>\n"
            f"🎯 TP: <code>{signal.take_profit}</code>\n\n"
        )
        if signal.mode == "SCALP":
            text += f"⏳ Бот автоматически проверит результат через <code>{signal.timeframe}</code>."
        else:
            text += "⏳ Бот отслеживает SL/TP и сообщит о результате."

        await callback.message.answer(text)
    except Exception:
        await callback.message.answer("⚠️ Не удалось открыть сделку. Попробуйте позже.")


@router.message(Command("stats"))
async def stats_handler(message: Message, repository: SignalRepository) -> None:
    user_id = message.from_user.id
    try:
        stats = await repository.get_user_stats(user_id)
        if stats["total"] == 0:
            await message.answer("📊 У вас нет завершённых сделок.")
            return
        await message.answer(
            "<b>📊 Статистика сделок</b>\n\n"
            f"Всего: <code>{stats['total']}</code>\n"
            f"Win: <code>{stats['wins']}</code> | Loss: <code>{stats['losses']}</code>\n"
            f"Win Rate: <code>{stats['winrate']:.1f}%</code>\n"
            f"Открытые: <code>{stats['open']}</code>\n"
            f"Средний P/L: <code>{stats['avg_pnl']:.2f}R</code>"
        )
    except Exception:
        await message.answer("⚠️ Не удалось получить статистику.")


@router.message(Command("trades"))
async def trades_handler(
    message: Message,
    repository: SignalRepository,
) -> None:
    user_id = message.from_user.id
    try:
        trades = await repository.get_open_trades(user_id)
        if not trades:
            await message.answer("📋 У вас нет открытых сделок.")
            return
        lines = ["<b>📋 Открытые сделки</b>\n"]
        for t in trades:
            lines.append(
                f"#{t['id']} · <code>{t['pair']}</code> · {t['direction']}\n"
                f"  Entry: <code>{t['entry']}</code> | SL: <code>{t['stop_loss']}</code> | TP: <code>{t['take_profit']}</code>"
            )
        await message.answer("\n".join(lines))
    except Exception:
        await message.answer("⚠️ Не удалось получить сделки.")


@router.callback_query(F.data == "act:refresh")
async def action_refresh_handler(
    callback: CallbackQuery,
    state: FSMContext,
    swing_use_case: GenerateSwingSignalUseCase,
    scalp_use_case: GenerateScalpSignalUseCase,
    futures_use_case: GenerateFuturesSignalUseCase,
) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    mode = data.get("mode")
    pair = data.get("pair")
    timeframe = data.get("timeframe")
    rr_target = _read_decimal(data.get("rr_target"))
    position_size = _read_decimal(data.get("position_size_usdt"))

    if not mode or not pair:
        await safe_callback_answer(callback, "Нет параметров для обновления.", show_alert=True)
        return

    user_id = callback.from_user.id
    strategy_type = data.get("strategy_type", "SWING")
    mode_label = "Фьючерсы" if strategy_type == "FUTURES" else {"SWING": "Swing", "SCALP": "Scalp"}.get(mode, mode)
    await show_analysis_progress(
        callback.message,
        mode=mode_label,
        asset_title=str(data.get("asset_title", pair)),
    )
    if mode == "SWING" and strategy_type == "FUTURES":
        dto = await futures_use_case.execute(
            user_id=user_id,
            pair_raw=pair,
            rr_target=rr_target,
            position_size=position_size,
        )
    elif mode == "SWING":
        dto = await swing_use_case.execute(
            user_id=user_id,
            pair_raw=pair,
            rr_target=rr_target,
            position_size=position_size,
        )
    elif mode == "FUTURES":
        dto = await futures_use_case.execute(
            user_id=user_id,
            pair_raw=pair,
            rr_target=rr_target,
            position_size=position_size,
        )
    else:
        instrument_code = data.get("instrument_code", "forex_pairs")
        from presentation.catalog.instruments import category_market
        market = category_market("SCALP", instrument_code) or "forex"
        if market == "forex" and is_weekend_utc():
            await callback.message.answer(
                "⛔ Рынок Forex закрыт до понедельника.\n"
                "Краткосрок по форексу работает только в рабочие дни."
            )
            return
        if not timeframe:
            await safe_callback_answer(callback, "Не выбран таймфрейм.", show_alert=True)
            return
        dto = await scalp_use_case.execute(
            user_id=user_id,
            pair_raw=pair,
            timeframe=timeframe,
            rr_target=rr_target,
            position_size=position_size,
        )

    await state.set_state(SignalFlow.CONFIRM)
    await state.update_data(signal=dto.signal.to_dict())
    keyboard = scalp_signal_actions_keyboard() if mode == "SCALP" else signal_actions_keyboard()
    await callback.message.answer(format_signal(dto.signal), reply_markup=keyboard)


@router.callback_query(SignalFlow.CONFIG_SIGNAL, F.data.startswith("cfg:rr:"))
async def config_rr_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    rr_raw = callback.data.split(":")[-1]
    if rr_raw not in {"2", "3", "4"}:
        await safe_callback_answer(callback, "Недопустимый R/R", show_alert=True)
        return
    rr_target = int(rr_raw)
    data = await state.get_data()
    mode = str(data.get("mode", ""))
    pair = str(data.get("pair", ""))
    timeframe = data.get("timeframe")
    if not mode or not pair:
        await safe_callback_answer(callback, "Сначала выберите актив.", show_alert=True)
        return
    position_size = _read_decimal(data.get("position_size_usdt"))
    await state.update_data(rr_target=rr_raw)
    try:
        await callback.message.edit_text(
            _signal_config_text(
                mode=mode,
                pair=pair,
                timeframe=str(timeframe) if timeframe else None,
                rr_target=rr_target,
                position_size=position_size,
            ),
            reply_markup=signal_config_keyboard(rr_target=rr_target, has_position=position_size is not None),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(SignalFlow.CONFIG_SIGNAL, F.data == "cfg:pos")
async def config_position_prompt_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    await state.set_state(SignalFlow.ENTER_POSITION)
    await callback.message.answer(
        "Введите размер позиции в USDT, например <code>150</code>.\n"
        "Минимум: <code>10</code>."
    )


@router.message(SignalFlow.ENTER_POSITION)
async def config_position_input_handler(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip().replace(",", ".")
    try:
        position_size = Decimal(raw)
    except InvalidOperation:
        await message.answer("Некорректное число. Пример: <code>150</code>.")
        return
    if position_size < Decimal("10"):
        await message.answer("Размер позиции слишком маленький. Укажите от <code>10</code> USDT.")
        return
    if position_size > Decimal("10000000"):
        await message.answer("Слишком большой размер позиции. Укажите меньше.")
        return

    data = await state.get_data()
    mode = str(data.get("mode", ""))
    pair = str(data.get("pair", ""))
    timeframe = data.get("timeframe")
    rr_target = int(str(data.get("rr_target", "2")))
    if not mode or not pair:
        await state.clear()
        await state.set_state(SignalFlow.SELECT_MODE)
        await message.answer("Сессия устарела. Выберите режим заново.", reply_markup=main_menu_keyboard())
        return

    await state.update_data(position_size_usdt=str(position_size))
    await state.set_state(SignalFlow.CONFIG_SIGNAL)
    await message.answer(
        _signal_config_text(
            mode=mode,
            pair=pair,
            timeframe=str(timeframe) if timeframe else None,
            rr_target=rr_target,
            position_size=position_size,
        ),
        reply_markup=signal_config_keyboard(rr_target=rr_target, has_position=True),
    )


@router.callback_query(SignalFlow.CONFIG_SIGNAL, F.data == "cfg:run")
async def config_run_signal_handler(
    callback: CallbackQuery,
    state: FSMContext,
    swing_use_case: GenerateSwingSignalUseCase,
    scalp_use_case: GenerateScalpSignalUseCase,
    futures_use_case: GenerateFuturesSignalUseCase,
) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    mode = data.get("mode")
    pair = data.get("pair")
    timeframe = data.get("timeframe")
    rr_target = _read_decimal(data.get("rr_target")) or Decimal("2")
    position_size = _read_decimal(data.get("position_size_usdt"))
    asset_title = str(data.get("asset_title", pair))

    if not mode or not pair:
        await safe_callback_answer(callback, "Сначала выберите актив.", show_alert=True)
        return

    user_id = callback.from_user.id
    strategy_type = data.get("strategy_type", "SWING")
    mode_label = "Фьючерсы" if strategy_type == "FUTURES" else {"SWING": "Swing", "SCALP": f"Scalp {timeframe}"}.get(mode, mode)
    await show_analysis_progress(
        callback.message,
        mode=mode_label,
        asset_title=asset_title,
    )
    if mode == "SWING" and strategy_type == "FUTURES":
        dto = await futures_use_case.execute(
            user_id=user_id,
            pair_raw=str(pair),
            rr_target=rr_target,
            position_size=position_size,
        )
    elif mode == "SWING":
        dto = await swing_use_case.execute(
            user_id=user_id,
            pair_raw=str(pair),
            rr_target=rr_target,
            position_size=position_size,
        )
    elif mode == "FUTURES":
        # Legacy: direct FUTURES mode from search
        dto = await futures_use_case.execute(
            user_id=user_id,
            pair_raw=str(pair),
            rr_target=rr_target,
            position_size=position_size,
        )
    else:
        instrument_code = data.get("instrument_code", "forex_pairs")
        from presentation.catalog.instruments import get_category
        category = get_category("SCALP", instrument_code)
        market = category.market if category else "forex"

        if market == "forex" and is_weekend_utc():
            await callback.message.answer(
                "⛔ Рынок Forex закрыт до понедельника.\n"
                "Краткосрок по форексу работает только в рабочие дни."
            )
            return
        if not timeframe:
            await safe_callback_answer(callback, "Не выбрана экспирация.", show_alert=True)
            return
        dto = await scalp_use_case.execute(
            user_id=user_id,
            pair_raw=str(pair),
            timeframe=str(timeframe),
            rr_target=rr_target,
            position_size=position_size,
        )

    await state.set_state(SignalFlow.CONFIRM)
    await state.update_data(
        signal=dto.signal.to_dict(),
        pair=dto.signal.pair,
        rr_target=str(rr_target),
        position_size_usdt=str(position_size) if position_size is not None else None,
    )
    await callback.message.answer(format_signal(dto.signal), reply_markup=signal_actions_keyboard())


@router.message(
    StateFilter(None),
    F.text,
    ~F.text.in_({BTN_SWING, BTN_SCALP, BTN_SEARCH, BTN_HELP}),
    ~F.text.startswith("/"),
)
async def unknown_message_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Не понял команду. Выберите режим из меню.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(
    SignalFlow.SELECT_MODE,
    F.text,
    ~F.text.in_({BTN_SWING, BTN_SCALP, BTN_SEARCH, BTN_HELP}),
    ~F.text.startswith("/"),
)
async def unknown_select_mode_handler(message: Message) -> None:
    await message.answer(
        "Выберите один из режимов через кнопки меню.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(SignalFlow.CONFIRM, F.text, ~F.text.in_({BTN_SWING, BTN_SCALP, BTN_SEARCH, BTN_HELP}))
async def unknown_confirm_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Возвращаю в меню. Выберите режим снова.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(SignalFlow.CONFIG_SIGNAL, F.text, ~F.text.in_({BTN_SWING, BTN_SCALP, BTN_SEARCH, BTN_HELP}))
async def unknown_config_handler(message: Message) -> None:
    await message.answer("Используйте inline-кнопки для выбора R/R и запуска сигнала.")
