"""Telegram channel logger handler for sending critical events to a monitoring channel."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from datetime import datetime, timezone

from aiogram import Bot


class TelegramChannelHandler(logging.Handler):
    """Logging handler that forwards ERROR+ messages to a Telegram channel.

    Messages are batched and sent periodically to avoid Telegram rate limits.
    """

    def __init__(
        self,
        bot: Bot,
        channel_id: int | str,
        *,
        min_level: int = logging.ERROR,
        flush_interval: float = 5.0,
        max_batch_size: int = 10,
    ) -> None:
        super().__init__(level=min_level)
        self._bot = bot
        self._channel_id = channel_id
        self._flush_interval = flush_interval
        self._max_batch_size = max_batch_size
        self._buffer: deque[str] = deque(maxlen=100)
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            ts = datetime.now(tz=timezone.utc).strftime("%H:%M:%S")
            level = record.levelname
            text = f"<b>[{level}]</b> <code>{ts}</code>\n<pre>{self._escape(msg[:3500])}</pre>"
            self._buffer.append(text)
        except Exception:
            self.handleError(record)

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    async def start(self) -> None:
        """Start the flush loop."""
        if self._task is None:
            self._task = asyncio.create_task(self._flush_loop())

    async def stop(self) -> None:
        """Flush remaining and stop."""
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self._flush_batch()

    async def _flush_loop(self) -> None:
        while True:
            await asyncio.sleep(self._flush_interval)
            await self._flush_batch()

    async def _flush_batch(self) -> None:
        async with self._lock:
            messages: list[str] = []
            while self._buffer and len(messages) < self._max_batch_size:
                messages.append(self._buffer.popleft())

        if not messages:
            return

        text = "\n\n".join(messages)
        try:
            await self._bot.send_message(
                chat_id=self._channel_id,
                text=text[:4000],
                parse_mode="HTML",
            )
        except Exception:
            # If sending fails, don't re-buffer to avoid infinite loops.
            pass
