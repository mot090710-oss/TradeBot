"""Custom aiogram filters bound to FSM payload."""

from __future__ import annotations

from aiogram.filters import Filter
from aiogram.fsm.context import FSMContext
from aiogram.types import TelegramObject


class ModeFilter(Filter):
    """Passes only when current FSM data has selected mode."""

    def __init__(self, expected_mode: str) -> None:
        self._expected_mode = expected_mode

    async def __call__(self, event: TelegramObject, state: FSMContext) -> bool:
        del event
        data = await state.get_data()
        return data.get("mode") == self._expected_mode
