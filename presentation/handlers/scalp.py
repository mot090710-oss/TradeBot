"""Handlers for Scalp (binary options) mode flow."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from domain.interfaces.repository import SignalRepository
from application.use_cases.generate_scalp_signal import GenerateScalpSignalUseCase
from presentation.catalog.instruments import category_market, get_asset, get_category, is_weekend_utc
from presentation.formatters.signal_formatter import format_signal
from presentation.handlers.callback_utils import safe_callback_answer
from presentation.handlers.progress import show_analysis_progress
from presentation.fsm.filters import ModeFilter
from presentation.fsm.states import SignalFlow
from presentation.keyboards.inline import (
    instrument_assets_keyboard,
    instrument_categories_keyboard,
    scalp_signal_actions_keyboard,
    timeframe_keyboard,
)
from presentation.keyboards.reply import BTN_SCALP, main_menu_keyboard

router = Router(name="scalp-router")


def _scalp_assets_keyboard(category_code: str, page: int = 0):
    return instrument_assets_keyboard(
        mode="SCALP",
        category_code=category_code,
        page=page,
        back_callback="backcat:SCALP",
        back_text="⬅️ К категориям",
    )


@router.message(F.text == BTN_SCALP)
async def scalp_mode_handler(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await state.update_data(mode="SCALP", pair=None, timeframe=None, signal=None)
    await message.answer(
        "Краткосрок: выберите категорию активов:",
        reply_markup=instrument_categories_keyboard(mode="SCALP"),
    )


@router.callback_query(F.data == "backcat:SCALP", ModeFilter("SCALP"))
async def scalp_back_to_categories(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    try:
        await callback.message.edit_text(
            "Краткосрок: выберите категорию активов:",
            reply_markup=instrument_categories_keyboard(mode="SCALP"),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("cat:SCALP:"), ModeFilter("SCALP"))
async def scalp_category_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    category_code = callback.data.split(":", maxsplit=2)[2]
    category = get_category("SCALP", category_code)
    if category is None:
        await safe_callback_answer(callback, "Категория не найдена.", show_alert=True)
        return
    # Weekend check: only block forex market, OTC works 24/7
    if category.market == "forex" and is_weekend_utc():
        await callback.message.answer(
            "⛔ Рынок Forex закрыт до понедельника.\n"
            "OTC-активы доступны даже на выходных!"
        )
        return
    await state.set_state(SignalFlow.SELECT_ASSET)
    await state.update_data(instrument_code=category_code, asset_page=0)
    try:
        await callback.message.edit_text(
            f"Категория: <b>{category.title}</b>\nВыберите актив:",
            reply_markup=_scalp_assets_keyboard(category_code=category_code, page=0),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("assetpg:SCALP:"), ModeFilter("SCALP"))
async def scalp_asset_page_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    _, mode, category_code, page_raw = callback.data.split(":")
    page = int(page_raw) if page_raw.isdigit() else 0
    category = get_category("SCALP", category_code)
    if category is None:
        page = 0
        category_code = "otc_forex"
    try:
        await callback.message.edit_text(
            f"Категория: <b>{get_category('SCALP', category_code).title if get_category('SCALP', category_code) else category_code}</b>\n"
            "Выберите актив:",
            reply_markup=_scalp_assets_keyboard(category_code=category_code, page=page),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(F.data.startswith("asset:SCALP:"), ModeFilter("SCALP"))
async def scalp_asset_handler(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    _, mode, category_code, index_raw = callback.data.split(":")
    asset = get_asset(mode, category_code, int(index_raw))
    if asset is None:
        await safe_callback_answer(callback, "Актив не найден.", show_alert=True)
        return

    await state.set_state(SignalFlow.SELECT_TIMEFRAME)
    await state.update_data(
        mode="SCALP",
        pair=asset.symbol,
        asset_title=asset.title,
        instrument_code=category_code,
        signal=None,
    )
    market = category_market("SCALP", category_code) or "otc"
    await callback.message.edit_text(
        f"Пара: <b>{asset.title}</b>\nВыберите время экспирации:",
        reply_markup=timeframe_keyboard(market=market),
    )


@router.callback_query(F.data == "backasset:SCALP", ModeFilter("SCALP"))
async def scalp_back_to_assets(callback: CallbackQuery, state: FSMContext) -> None:
    await safe_callback_answer(callback)
    data = await state.get_data()
    category_code = data.get("instrument_code", "otc_forex")
    await state.set_state(SignalFlow.SELECT_ASSET)
    await state.update_data(asset_page=0)
    category = get_category("SCALP", category_code)
    title = category.title if category else category_code
    try:
        await callback.message.edit_text(
            f"Категория: <b>{title}</b>\nВыберите актив:",
            reply_markup=_scalp_assets_keyboard(category_code=category_code, page=0),
        )
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


@router.callback_query(SignalFlow.SELECT_TIMEFRAME, F.data.startswith("tf:"), ModeFilter("SCALP"))
async def scalp_timeframe_handler(
    callback: CallbackQuery,
    state: FSMContext,
    scalp_use_case: GenerateScalpSignalUseCase,
    repository: SignalRepository,
) -> None:
    """Generate binary-options signal immediately after timeframe selection."""
    await safe_callback_answer(callback)
    data = await state.get_data()
    instrument_code = data.get("instrument_code", "forex_pairs")
    category = get_category("SCALP", instrument_code)
    market = category.market if category else "forex"

    if market == "forex" and is_weekend_utc():
        await callback.message.answer(
            "⛔ Рынок Forex закрыт до понедельника.\n"
            "Краткосрок по форексу работает только в рабочие дни."
        )
        return
    timeframe = callback.data.split(":", maxsplit=1)[1]
    pair = data.get("pair")
    asset_title = str(data.get("asset_title", pair))
    if not pair:
        await safe_callback_answer(callback, "Сначала укажите пару", show_alert=True)
        return

    await state.update_data(mode="SCALP", pair=pair, timeframe=timeframe)
    user_id = callback.from_user.id

    await show_analysis_progress(
        callback.message, mode=f"Scalp {timeframe}", asset_title=asset_title,
    )
    dto = await scalp_use_case.execute(
        user_id=user_id, pair_raw=pair, timeframe=timeframe,
    )

    await state.set_state(SignalFlow.CONFIRM)
    await state.update_data(signal=dto.signal.to_dict())

    # Auto-track scalp signal — open trade record for monitoring
    try:
        trade_id = await repository.open_trade(user_id=user_id, signal=dto.signal)
        tracking_note = f"\n\n⏳ Результат через <code>{dto.signal.timeframe}</code> (сделка #{trade_id})"
    except Exception:
        tracking_note = ""

    await callback.message.answer(
        format_signal(dto.signal) + tracking_note,
        reply_markup=scalp_signal_actions_keyboard(),
    )


@router.message(SignalFlow.SELECT_TIMEFRAME, ModeFilter("SCALP"))
async def scalp_timeframe_unknown(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    instrument_code = data.get("instrument_code", "otc_forex")
    market = category_market("SCALP", instrument_code) or "otc"
    await message.answer(
        "Пожалуйста, выберите время экспирации кнопками ниже.",
        reply_markup=timeframe_keyboard(market=market),
    )


@router.message(SignalFlow.SELECT_ASSET, ModeFilter("SCALP"))
@router.message(SignalFlow.ENTER_TICKER, ModeFilter("SCALP"))
async def scalp_unknown_asset_input(message: Message, state: FSMContext) -> None:
    await message.answer(
        "Выберите актив кнопками ниже.",
    )


@router.message(SignalFlow.SELECT_INSTRUMENT, ModeFilter("SCALP"))
async def scalp_unknown_instrument_input(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Выберите режим заново.",
        reply_markup=main_menu_keyboard(),
    )