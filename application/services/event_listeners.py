"""Event listener registration for signal lifecycle events."""

from __future__ import annotations

import logging

from core.events import ErrorEvent, EventDispatcher, SignalGeneratedEvent, SignalStoredEvent
from core.metrics import MetricsCollector
from domain.interfaces.repository import SignalRepository


async def register_signal_event_listeners(
    dispatcher: EventDispatcher,
    logger: logging.Logger,
    metrics: MetricsCollector,
    repository: SignalRepository,
) -> None:
    """Register core listeners for persistence, metrics and diagnostics."""

    async def persist_signal(event: SignalGeneratedEvent) -> None:
        if event.signal is None or not event.persist:
            return
        signal_id = await repository.save_signal(user_id=event.user_id, signal=event.signal)
        event.signal_id = signal_id
        await dispatcher.publish(
            SignalStoredEvent(user_id=event.user_id, signal_id=signal_id, signal=event.signal)
        )

    async def on_signal_generated(event: SignalGeneratedEvent) -> None:
        if event.signal is None:
            return
        await metrics.increment_signal_generation()
        logger.info(
            "event=signal_generated user_id=%s pair=%s mode=%s score=%s",
            event.user_id,
            event.signal.pair,
            event.signal.mode,
            event.signal.score,
        )

    async def on_signal_stored(event: SignalStoredEvent) -> None:
        if event.signal is None:
            return
        logger.info(
            "event=signal_stored signal_id=%s user_id=%s pair=%s",
            event.signal_id,
            event.user_id,
            event.signal.pair,
        )

    async def on_error(event: ErrorEvent) -> None:
        await metrics.increment_error()
        logger.error(
            "event=error context=%s user_id=%s pair=%s error=%s",
            event.context,
            event.user_id,
            event.pair,
            event.error,
        )

    await dispatcher.register(SignalGeneratedEvent, persist_signal)
    await dispatcher.register(SignalGeneratedEvent, on_signal_generated)
    await dispatcher.register(SignalStoredEvent, on_signal_stored)
    await dispatcher.register(ErrorEvent, on_error)

