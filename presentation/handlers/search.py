"""Handlers for the asset search feature."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from application.use_cases.search_asset import SearchAssetUseCase
from presentation.catalog.asset_search import find_modes_for_symbol
from presentation.formatters.asset_card_formatter import format_asset_card
from presentation.fsm.states import SignalFlow
from presentation.handlers.callback_utils import safe_callback_answer
from presentation.keyboards.reply import BTN_SEARCH, main_menu_keyboard

router = Router(name="search-router")


def _asset_actions_keyboard(symbol: str, modes: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """Build inline keyboard with analysis buttons for found asset."""
    rows: list[list[InlineKeyboardButton]] = []

    for mode, cat_title in modes:
        if mode == "SWING":
            rows.append([InlineKeyboardButton(
                text=f"📈 Анализ (Долгосрок)",
                callback_data=f"search:analyze:SWING:{symbol}",
            )])
        elif mode == "FUTURES":
            rows.append([InlineKeyboardButton(
                text=f"📊 Анализ (Долгосрок / Фьючерсы)",
                callback_data=f"search:analyze:FUTURES:{symbol}",
            )])
        else:
            rows.append([InlineKeyboardButton(
                text=f"⚡ Анализ (Скальп)",
                callback_data=f"search:analyze:SCALP:{symbol}",
            )])

    rows.append([
        InlineKeyboardButton(text="🔄 Новый поиск", callback_data="search:new"),
        InlineKeyboardButton(text="⬅️ Меню", callback_data="act:menu"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# ── Entry points ──────────────────────────────────────────────────────────

@router.message(Command("search"))
async def search_command_handler(message: Message, state: FSMContext) -> None:
    """Handle /search command — ask user for ticker."""
    await state.set_state(SignalFlow.SEARCH_ASSET)
    await state.update_data(mode=None, pair=None)
    await message.answer(
        "🔎 <b>Поиск актива</b>\n\n"
        "Введите название или тикер актива:\n"
        "<i>Например: BTC, ethereum, gold, EUR/USD, tesla</i>",
    )


@router.message(F.text == BTN_SEARCH)
async def search_button_handler(message: Message, state: FSMContext) -> None:
    """Handle search button from main menu."""
    await state.set_state(SignalFlow.SEARCH_ASSET)
    await state.update_data(mode=None, pair=None)
    await message.answer(
        "🔎 <b>Поиск актива</b>\n\n"
        "Введите название или тикер актива:\n"
        "<i>Например: BTC, ethereum, gold, EUR/USD, tesla</i>",
    )


@router.callback_query(F.data == "search:new")
async def search_new_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Return to search input."""
    await safe_callback_answer(callback)
    await state.set_state(SignalFlow.SEARCH_ASSET)
    await callback.message.answer(
        "🔎 Введите название или тикер актива:",
    )


# ── Text input: perform search ───────────────────────────────────────────

@router.message(SignalFlow.SEARCH_ASSET)
async def search_query_handler(
    message: Message,
    state: FSMContext,
    search_use_case: SearchAssetUseCase,
) -> None:
    """Process user's search query."""
    raw_query = (message.text or "").strip()
    if not raw_query or len(raw_query) > 50:
        await message.answer(
            "Введите корректный тикер (1-50 символов).\n"
            "<i>Например: BTC, gold, EUR/USD</i>",
        )
        return

    # Show "searching..." feedback
    progress_msg = await message.answer("🔍 Ищу актив…")

    card = await search_use_case.execute(raw_query)

    if card is None:
        await progress_msg.edit_text(
            f"❌ Актив <code>{raw_query}</code> не найден.\n\n"
            "Попробуйте другой тикер или название.\n"
            "<i>Примеры: BTC, ethereum, gold, EUR/USD</i>",
        )
        return

    # Save found asset in state for follow-up actions
    await state.update_data(
        search_symbol=card.symbol,
        search_title=card.title,
    )

    text = format_asset_card(card)
    keyboard = _asset_actions_keyboard(card.symbol, card.modes)

    await progress_msg.edit_text(text, reply_markup=keyboard, disable_web_page_preview=True)


# ── Quick-analyze callbacks ───────────────────────────────────────────────

@router.callback_query(F.data.startswith("search:analyze:"))
async def search_analyze_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Redirect user to the appropriate analysis flow."""
    await safe_callback_answer(callback)
    parts = callback.data.split(":", maxsplit=3)
    if len(parts) < 4:
        return

    mode = parts[2]  # SWING, FUTURES, or SCALP
    symbol = parts[3]

    if mode in ("SWING", "FUTURES"):
        # Set up state as if user selected the asset through Swing menu
        strategy_type = "FUTURES" if mode == "FUTURES" else "SWING"
        await state.clear()
        await state.set_state(SignalFlow.CONFIG_SIGNAL)
        await state.update_data(
            mode="SWING",
            strategy_type=strategy_type,
            pair=symbol,
            asset_title=symbol,
            rr_target="2",
        )
        # Import here to avoid circular imports
        from presentation.keyboards.inline import signal_config_keyboard

        mode_label = "Долгосрок (Фьючерсы)" if strategy_type == "FUTURES" else "Долгосрок"
        mode_icon = "📊" if strategy_type == "FUTURES" else "📈"
        await callback.message.answer(
            f"<b>{mode_icon} {mode_label}-анализ:</b> <code>{symbol}</code>\n\n"
            "Настройте параметры и нажмите <b>Получить сигнал</b>.",
            reply_markup=signal_config_keyboard(rr_target=2, has_position=False),
        )
    elif mode == "SCALP":
        # Set up state for Scalp: go to timeframe selection
        await state.clear()
        await state.set_state(SignalFlow.SELECT_TIMEFRAME)
        await state.update_data(
            mode="SCALP",
            pair=symbol,
            asset_title=symbol,
            instrument_code="forex_pairs",
        )
        from presentation.keyboards.inline import timeframe_keyboard

        # Determine market type for correct timeframe keyboard
        modes = find_modes_for_symbol(symbol)
        market = "otc"
        for m, cat in modes:
            if m == "SCALP":
                market = cat.market
                break

        await callback.message.answer(
            f"<b>⚡ Скальп-анализ:</b> <code>{symbol}</code>\n\n"
            "Выберите время экспирации:",
            reply_markup=timeframe_keyboard(market=market),
        )
