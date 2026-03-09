"""Handlers for Swing mode flow."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from application.use_cases.errors import (
    IndicatorDataError,
    InvalidTickerError,
    MarketUnavailableError,
    PairCooldownError,
    RequestRateLimitError,
    RiskValidationError,
    TickerNotFoundError,
)
from application.use_cases.generate_swing_signal import GenerateSwingSignalUseCase
from presentation.catalog.instruments import get_asset, get_category
from presentation.formatters.signal_formatter import format_signal
from presentation.fsm.filters import ModeFilter
from presentation.fsm.states import SignalFlow
from presentation.handlers.progress import show_analysis_progress
from presentation.keyboards.inline import (
    instrument_assets_keyboard,
    instrument_categories_keyboard,
    signal_actions_keyboard,
)
from presentation.keyboards.reply import BTN_SWING, main_menu_keyboard

router = Router(name="swing-router")


@router.message(F.text == BTN_SWING)
async def swing_mode_handler(message: Message, state: FSMContext) -> None:
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await state.update_data(mode="SWING", timeframe="4h", signal=None, pair=None)
    await message.answer(
        "Выберите класс инструмента для долгосрочного анализа:",
        reply_markup=instrument_categories_keyboard(mode="SWING"),
    )


@router.callback_query(F.data == "backcat:SWING", ModeFilter("SWING"))
async def swing_back_to_categories(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SignalFlow.SELECT_INSTRUMENT)
    await callback.message.edit_text(
        "Выберите класс инструмента для долгосрочного анализа:",
        reply_markup=instrument_categories_keyboard(mode="SWING"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("cat:SWING:"), ModeFilter("SWING"))
async def swing_category_handler(callback: CallbackQuery, state: FSMContext) -> None:
    category_code = callback.data.split(":", maxsplit=2)[2]
    category = get_category("SWING", category_code)
    if category is None:
        await callback.answer("Класс инструмента не найден.", show_alert=True)
        return

    await state.set_state(SignalFlow.SELECT_ASSET)
    await state.update_data(instrument_code=category_code, asset_page=0)
    await callback.message.edit_text(
        f"Класс: <b>{category.title}</b>\nВыберите актив:",
        reply_markup=instrument_assets_keyboard(mode="SWING", category_code=category_code, page=0),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("assetpg:SWING:"), ModeFilter("SWING"))
async def swing_asset_page_handler(callback: CallbackQuery) -> None:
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


@router.callback_query(F.data.startswith("asset:SWING:"), ModeFilter("SWING"))
async def swing_asset_handler(
    callback: CallbackQuery,
    state: FSMContext,
    swing_use_case: GenerateSwingSignalUseCase,
) -> None:
    _, mode, category_code, index_raw = callback.data.split(":")
    asset = get_asset(mode, category_code, int(index_raw))
    if asset is None:
        await callback.answer("Актив не найден.", show_alert=True)
        return

    await state.update_data(
        mode="SWING",
        instrument_code=category_code,
        pair=asset.symbol,
        asset_title=asset.title,
        timeframe="4h",
    )
    await show_analysis_progress(callback.message, mode="Swing", asset_title=asset.title)

    user_id = callback.from_user.id
    try:
        dto = await swing_use_case.execute(user_id=user_id, pair_raw=asset.symbol)
    except InvalidTickerError:
        await callback.message.answer("❌ Неверный формат.\nВведите пару как <code>BTC/USDT</code>")
        await callback.answer()
        return
    except TickerNotFoundError:
        await callback.message.answer(
            "❌ Пара <code>{pair}</code> не найдена на Bybit.\n"
            "Проверьте написание или попробуйте другую пару.".format(pair=asset.symbol)
        )
        await callback.answer()
        return
    except IndicatorDataError:
        await callback.message.answer(
            "⚠️ Недостаточно свечей для расчёта индикаторов на <code>4h</code>.\n"
            "Попробуйте другой актив или повторите позже."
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
    await state.update_data(signal=dto.signal.to_dict(), pair=dto.signal.pair)
    await callback.message.answer(format_signal(dto.signal), reply_markup=signal_actions_keyboard())
    await callback.answer()


@router.message(SignalFlow.SELECT_INSTRUMENT, ModeFilter("SWING"))
@router.message(SignalFlow.SELECT_ASSET, ModeFilter("SWING"))
async def swing_unknown_input(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(SignalFlow.SELECT_MODE)
    await message.answer(
        "Не удалось обработать ввод. Выберите режим заново.",
        reply_markup=main_menu_keyboard(),
    )
