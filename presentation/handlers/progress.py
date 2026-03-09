"""Helpers to show short analysis progress before signal generation."""

from __future__ import annotations

import asyncio

from aiogram.types import Message


async def show_analysis_progress(message: Message, *, mode: str, asset_title: str) -> None:
    """Render a quick, human-readable analysis progress sequence."""

    progress = await message.answer(
        f"🧠 Анализирую <code>{asset_title}</code> ({mode})...\n"
        "1/3 Подключение к рынку Bybit"
    )
    await asyncio.sleep(0.35)
    await progress.edit_text(
        f"🧠 Анализирую <code>{asset_title}</code> ({mode})...\n"
        "2/3 Расчет индикаторов и фильтров"
    )
    await asyncio.sleep(0.35)
    await progress.edit_text(
        f"🧠 Анализирую <code>{asset_title}</code> ({mode})...\n"
        "3/3 Формирование торгового сценария"
    )
    await asyncio.sleep(0.35)
    await progress.delete()
