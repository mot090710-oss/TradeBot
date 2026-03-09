"""Handlers for Scalp mode flow."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from application.use_cases.errors import (
    IndicatorDataError,
    MarketUnavailableError,
    PairCooldownError,
    RequestRateLimitError,
    RiskValidationError,
    TickerNotFoundError,
)
from application.use_cases.generate_scalp_signal import GenerateScalpSignalUseCase
from presentation.catalog.instruments import get_asset, get_category
from presentation.formatters.signal_formatter import format_signal
from presentation.fsm.filters import ModeFilter
from presentation.fsm.states import SignalFlow
from presentation.handlers.progress import show_analysis_progress
from presentation.keyboards.inline import (
    instrument_assets_keyboard,
    instrument_categories_keyboard,
    signal_actions_keyboard,
    timeframe_keyboard,
)
from presentation.keyboards.reply import BTN_SCALP, main_menu_keyboard

router = Router(name="scalp-router")


@router.message(F.text == BTN_SCALP)
async def scalp_mode_handler(message: Message, state: FSMContext) -> None:
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await state.update_data(mode="SCALP", pair=None, timeframe=None, signal=None)
    await message.answer(
        "Выберите класс инструмента для краткосрочного анализа:",
        reply_markup=instrument_categories_keyboard(mode="SCALP"),
    )


@router.callback_query(F.data == "backcat:SCALP", ModeFilter("SCALP"))
async def scalp_back_to_categories(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await callback.message.edit_text(
        "Выберите класс инструмента для краткосрочного анализа:",
        reply_markup=instrument_categories_keyboard(mode="SCALP"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("cat:SCALP:"), ModeFilter("SCALP"))
async def scalp_category_handler(callback: CallbackQuery, state: FSMContext) -> None:
    category_code = callback.data.split(":", maxsplit=2)[2]
    category = get_category("SCALP", category_code)
    if category is None:
        await callback.answer("Класс инструмента не найден.", show_alert=True)
        return

    await state.set_state(SignalFlow.SELECT_ASSET)
    await state.update_data(instrument_code=category_code, asset_page=0)
    await callback.message.edit_text(
        f"Класс: <b>{category.title}</b>\nВыберите актив:",
        reply_markup=instrument_assets_keyboard(mode="SCALP", category_code=category_code, page=0),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("assetpg:SCALP:"), ModeFilter("SCALP"))
async def scalp_asset_page_handler(callback: CallbackQuery) -> None:
    _, mode, category_code, page_raw = callback.data.split(":")
    page = int(page_raw)
    category = get_category(mode, category_code)
    if category is None:
        await callback.answer("Класс инструмента не найден.", show_alert=True)
        return
    await callback.message.edit_text(
        f"Класс: <b>{category.title}</b>\nВыберите актив:",
        reply_markup=instrument_assets_keyboard(mode=mode, category_code=category_code, page=page),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("asset:SCALP:"), ModeFilter("SCALP"))
async def scalp_asset_handler(callback: CallbackQuery, state: FSMContext) -> None:
    _, mode, category_code, index_raw = callback.data.split(":")
    asset = get_asset(mode, category_code, int(index_raw))
    if asset is None:
        await callback.answer("Актив не найден.", show_alert=True)
        return

    await state.set_state(SignalFlow.SELECT_TIMEFRAME)
    await state.update_data(
        mode="SCALP",
        pair=asset.symbol,
        asset_title=asset.title,
        instrument_code=category_code,
        signal=None,
    )
    await callback.message.edit_text(
        f"Актив: <b>{asset.title}</b>\nВыберите таймфрейм для scalp-сигнала:",
        reply_markup=timeframe_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "backasset:SCALP", ModeFilter("SCALP"))
async def scalp_back_to_assets(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    category_code = data.get("instrument_code")
    if not category_code:
        await callback.answer("Сначала выберите класс инструмента.", show_alert=True)
        return
    category = get_category("SCALP", category_code)
    if category is None:
        await callback.answer("Класс инструмента не найден.", show_alert=True)
        return

    await state.set_state(SignalFlow.SELECT_ASSET)
    await callback.message.edit_text(
        f"Класс: <b>{category.title}</b>\nВыберите актив:",
        reply_markup=instrument_assets_keyboard(mode="SCALP", category_code=category_code, page=0),
    )
    await callback.answer()


@router.callback_query(SignalFlow.SELECT_TIMEFRAME, F.data.startswith("tf:"), ModeFilter("SCALP"))
async def scalp_timeframe_handler(
    callback: CallbackQuery,
    state: FSMContext,
    scalp_use_case: GenerateScalpSignalUseCase,
) -> None:
    timeframe = callback.data.split(":", maxsplit=1)[1]
    data = await state.get_data()

    pair = data.get("pair")
    asset_title = data.get("asset_title", pair)
    if not pair:
        await callback.answer("Сначала укажите пару", show_alert=True)
        return

    await show_analysis_progress(callback.message, mode="Scalp", asset_title=asset_title)
    user_id = callback.from_user.id
    try:
        dto = await scalp_use_case.execute(user_id=user_id, pair_raw=pair, timeframe=timeframe)
    except TickerNotFoundError:
        await callback.message.answer(
            "❌ Пара <code>{pair}</code> не найдена на Bybit.\n"
            "Проверьте написание или попробуйте другую пару.".format(pair=pair)
        )
        await callback.answer()
        return
    except IndicatorDataError:
        await callback.message.answer(
            f"⚠️ Недостаточно свечей для расчёта индикаторов на <code>{timeframe}</code>.\n"
            "Попробуйте другой таймфрейм или повторите позже."
        )
        await callback.answer()
        return
    except MarketUnavailableError:
        await callback.message.answer(
            "⚠️ Bybit временно недоступна или ответ слишком долгий.\n"
            "Повторите через минуту."
        )
        await callback.answer()
        return
    except RequestRateLimitError as exc:
        await callback.message.answer(
            "⏳ Слишком много запросов.\n"
            f"Подождите <code>{exc.retry_after_seconds}</code> сек и попробуйте снова."
        )
        await callback.answer()
        return
    except PairCooldownError as exc:
        await callback.message.answer(
            f"🧊 Для <code>{exc.pair}</code> действует cooldown.\n"
            f"Следующее обновление будет доступно через <code>{exc.retry_after_seconds}</code> сек."
        )
        await callback.answer()
        return
    except RiskValidationError as exc:
        await callback.message.answer(f"⚠️ Сигнал отклонен risk-правилами: <code>{exc}</code>")
        await callback.answer()
        return

    await state.set_state(SignalFlow.CONFIRM)
    await state.update_data(
        mode="SCALP",
        pair=dto.signal.pair,
        timeframe=timeframe,
        signal=dto.signal.to_dict(),
    )
    await callback.message.answer(format_signal(dto.signal), reply_markup=signal_actions_keyboard())
    await callback.answer()


@router.message(SignalFlow.SELECT_TIMEFRAME, ModeFilter("SCALP"))
async def scalp_timeframe_unknown(message: Message, state: FSMContext) -> None:
    await message.answer("Пожалуйста, выберите таймфрейм кнопками ниже.", reply_markup=timeframe_keyboard())


@router.message(SignalFlow.SELECT_INSTRUMENT, ModeFilter("SCALP"))
@router.message(SignalFlow.SELECT_ASSET, ModeFilter("SCALP"))
@router.message(SignalFlow.ENTER_TICKER, ModeFilter("SCALP"))
async def scalp_unknown_input(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Не удалось обработать ввод. Выберите режим заново.",
        reply_markup=main_menu_keyboard(),
    )
