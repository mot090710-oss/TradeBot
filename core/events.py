"""Domain/application events and an async dispatcher."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any

from domain.models.signal import Signal

EventListener = Callable[[Any], Awaitable[None]]


@dataclass(slots=True)
class BaseEvent:
    """Base event metadata."""

    created_at: datetime = field(default_factory=lambda: datetime.now(tz=timezone.utc))


@dataclass(slots=True)
class SignalGeneratedEvent(BaseEvent):
    user_id: int = 0
    signal: Signal | None = None
    persist: bool = True
    signal_id: int | None = None


@dataclass(slots=True)
class SignalStoredEvent(BaseEvent):
    user_id: int = 0
    signal_id: int = 0
    signal: Signal | None = None


@dataclass(slots=True)
class ErrorEvent(BaseEvent):
    context: str = ""
    error: str = ""
    user_id: int | None = None
    pair: str | None = None


class EventDispatcher:
    """Event bus with async listeners."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._listeners: dict[type[Any], list[EventListener]] = defaultdict(list)
        self._lock = asyncio.Lock()
        self._logger = logger

    async def register(self, event_type: type[Any], listener: EventListener) -> None:
        async with self._lock:
            self._listeners[event_type].append(listener)

    async def publish(self, event: Any) -> None:
        listeners = list(self._listeners.get(type(event), []))
        if not listeners:
            return

        for listener in listeners:
            try:
                await listener(event)
            except Exception as exc:  # pragma: no cover - defensive path
                if self._logger:
                    self._logger.exception("Event listener failed: %s", exc)
