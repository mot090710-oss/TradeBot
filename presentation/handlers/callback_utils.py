"""Utilities for safe callback acknowledgements."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery


async def safe_callback_answer(
    callback: CallbackQuery,
    text: str | None = None,
    show_alert: bool = False,
) -> None:
    """Answer callback without failing on expired/duplicate query IDs."""

    try:
        await callback.answer(text=text, show_alert=show_alert)
    except TelegramBadRequest as exc:
        # Telegram callback queries expire quickly; ignore late acknowledgements.
        message = str(exc).lower()
        if "query is too old" in message or "query id is invalid" in message:
            return
        raise
