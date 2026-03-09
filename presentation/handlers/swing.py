"""Handlers for Swing mode flow."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from presentation.catalog.instruments import (
    category_market,
    get_asset,
    get_category,
    is_futures_category,
    is_weekend_utc,
)
from presentation.handlers.callback_utils import safe_callback_answer
from presentation.fsm.filters import ModeFilter
from presentation.fsm.states import SignalFlow
from presentation.keyboards.inline import (
    instrument_assets_keyboard,
    instrument_categories_keyboard,
    signal_config_keyboard,
)
from presentation.keyboards.reply import BTN_HELP, BTN_SCALP, BTN_SEARCH, BTN_SWING, main_menu_keyboard

router = Router(name="swing-router")


@router.message(F.text == BTN_SWING)
async def swing_mode_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await state.update_data(mode="SWING", timeframe="4h", signal=None, pair=None)
    await message.answer(
        "Выберите класс инструмента для долгосрочного анализа:",
        reply_markup=instrument_categories_keyboard(mode="SWING"),
    )


@router.callback_query(F.data == "backcat:SWING", ModeFilter("SWING"))
async def swing_back_to_categories(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    try:
        await callback.message.edit_text(
            "Выберите класс инструмента для долгосрочного анализа:",
            reply_markup=instrument_categories_keyboard(mode="SWING"),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("cat:SWING:"), ModeFilter("SWING"))
async def swing_category_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    category_code = callback.data.split(":", maxsplit=2)[2]
    category = get_category("SWING", category_code)
    if category is None:
        await safe_callback_answer(callback, "Класс инструмента не найден.", show_alert=True)
        return
    market = category_market("SWING", category_code)
    if market not in ("crypto", "otc") and is_weekend_utc():
        await callback.message.answer(
            "⛔ Рынок <code>{title}</code> закрыт до понедельника.\n"
            "На выходных доступны только криптовалюта и OTC.".format(title=category.title)
        )
        return

    await state.set_state(SignalFlow.SELECT_ASSET)
    await state.update_data(instrument_code=category_code, asset_page=0)
    try:
        await callback.message.edit_text(
            f"Класс: <b>{category.title}</b>\nВыберите актив:",
            reply_markup=instrument_assets_keyboard(mode="SWING", category_code=category_code, page=0),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("assetpg:SWING:"), ModeFilter("SWING"))
async def swing_asset_page_handler(callback: CallbackQuery) -> None:
    await safe_callback_answer(callback)
    _, mode, category_code, page_raw = callback.data.split(":")
    page = int(page_raw)
    category = get_category(mode, category_code)
    if category is None:
        await safe_callback_answer(callback, "Класс инструмента не найден.", show_alert=True)
        return
    try:
        await callback.message.edit_text(
            f"Класс: <b>{category.title}</b>\nВыберите актив:",
            reply_markup=instrument_assets_keyboard(mode=mode, category_code=category_code, page=page),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("asset:SWING:"), ModeFilter("SWING"))
async def swing_asset_handler(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    await safe_callback_answer(callback)
    _, mode, category_code, index_raw = callback.data.split(":")
    asset = get_asset(mode, category_code, int(index_raw))
    if asset is None:
        await safe_callback_answer(callback, "Актив не найден.", show_alert=True)
        return

    await state.update_data(
        mode="SWING",
        instrument_code=category_code,
        strategy_type="FUTURES" if is_futures_category(category_code) else "SWING",
        pair=asset.symbol,
        asset_title=asset.title,
        timeframe="4h",
        rr_target="2",
        position_size_usdt=None,
        signal=None,
    )
    await state.set_state(SignalFlow.CONFIG_SIGNAL)
    await callback.message.answer(
        "Настройте параметры сигнала:\n"
        f"• Актив: <code>{asset.symbol}</code>\n"
        "• Выберите целевой R/R\n"
        "• При желании укажите размер позиции (USDT)",
        reply_markup=signal_config_keyboard(rr_target=2, has_position=False),
    )


@router.message(SignalFlow.SELECT_INSTRUMENT, ModeFilter("SWING"))
@router.message(SignalFlow.SELECT_ASSET, ModeFilter("SWING"))
async def swing_unknown_input(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Не удалось обработать ввод. Выберите режим заново.",
        reply_markup=main_menu_keyboard(),
    )


@router.message(SignalFlow.CONFIG_SIGNAL, ModeFilter("SWING"), ~F.text.in_({BTN_SWING, BTN_SCALP, BTN_SEARCH, BTN_HELP}))
async def swing_unknown_config_input(message: Message) -> None:
    await message.answer("Используйте кнопки выбора R/R или 'Получить сигнал'.")
