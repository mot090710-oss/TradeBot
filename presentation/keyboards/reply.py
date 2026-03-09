"""Reply keyboards for top-level bot navigation."""

from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup


BTN_SWING = "📈 Долгосрок (Свинг)"
BTN_SCALP = "⚡ Краткосрок (Скальпинг)"
BTN_SEARCH = "🔍 Поиск актива"
BTN_HELP = "ℹ️ Помощь"


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    """Main menu with required swing/scalp actions."""

    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SWING), KeyboardButton(text=BTN_SCALP)],
            [KeyboardButton(text=BTN_SEARCH), KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
        one_time_keyboard=False,
    )
