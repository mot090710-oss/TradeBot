"""Centralized error handling middleware for aiogram updates."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from application.use_cases.errors import (
    IndicatorDataError,
    InvalidTickerError,
    MarketUnavailableError,
    PairCooldownError,
    RequestRateLimitError,
    RiskValidationError,
    TickerNotFoundError,
)
from core.metrics import MetricsCollector
from domain.interfaces.market_errors import MarketProviderError


class ErrorHandlerMiddleware(BaseMiddleware):
    """Catches use-case and unhandled exceptions, sends user-friendly messages."""

    def __init__(self, logger: logging.Logger, metrics: MetricsCollector) -> None:
        super().__init__()
        self._logger = logger
        self._metrics = metrics

    @staticmethod
    def _get_chat_id(event: TelegramObject) -> int | None:
        if not isinstance(event, Update):
            return None
        if event.message:
            return event.message.chat.id
        if event.callback_query and event.callback_query.message:
            return event.callback_query.message.chat.id  # type: ignore[union-attr]
        return None

    @staticmethod
    def _get_user_id(event: TelegramObject) -> int | None:
        if not isinstance(event, Update):
            return None
        if event.message and event.message.from_user:
            return event.message.from_user.id
        if event.callback_query and event.callback_query.from_user:
            return event.callback_query.from_user.id
        return None

    def _map_known_error(self, exc: Exception) -> str | None:
        """Return a user-facing message for known use-case exceptions, or None."""
        if isinstance(exc, InvalidTickerError):
            return "❌ Неверный формат пары."
        if isinstance(exc, TickerNotFoundError):
            return "❌ Пара не найдена на бирже. Проверьте написание."
        if isinstance(exc, IndicatorDataError):
            return f"⚠️ Недостаточно данных для анализа: {exc}"
        if isinstance(exc, MarketUnavailableError):
            return "⚠️ Биржа временно недоступна. Повторите через минуту."
        if isinstance(exc, RequestRateLimitError):
            return f"⏳ Слишком много запросов. Подождите {exc.retry_after_seconds} сек."
        if isinstance(exc, PairCooldownError):
            return f"🧊 Cooldown для {exc.pair}: {exc.retry_after_seconds} сек."
        if isinstance(exc, RiskValidationError):
            return f"⚠️ Сигнал отклонен risk-правилами: {exc}"
        if isinstance(exc, MarketProviderError):
            return "⚠️ Нет данных для запрошенного актива. Попробуйте другой актив или таймфрейм."
        return None

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except Exception as exc:
            user_msg = self._map_known_error(exc)

            if user_msg is not None:
                # Known business error — send friendly message, no traceback log
                self._logger.info(
                    "Business error user=%s: %s",
                    self._get_user_id(event),
                    exc,
                )
            else:
                # Unknown error — log full traceback
                await self._metrics.increment_error()
                self._logger.error(
                    "Unhandled exception in handler user_id=%s error=%s\n%s",
                    self._get_user_id(event),
                    exc,
                    traceback.format_exc(),
                )
                user_msg = "⚠️ Произошла внутренняя ошибка. Попробуйте позже или нажмите /start."

            try:
                bot = data.get("bot")
                chat_id = self._get_chat_id(event)
                if bot and chat_id:
                    await bot.send_message(chat_id=chat_id, text=user_msg)
            except Exception:
                self._logger.debug("Failed to send error message to user", exc_info=True)
