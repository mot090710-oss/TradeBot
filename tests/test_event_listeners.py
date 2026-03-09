"""Tests for application event listener wiring."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import logging

import pytest

from application.services.event_listeners import register_signal_event_listeners
from core.events import ErrorEvent, EventDispatcher, SignalGeneratedEvent
from core.metrics import MetricsCollector
from domain.models.signal import Signal
from conftest import FakeRepository


def _signal() -> Signal:
    return Signal(
        pair="BTC/USDT",
        mode="SWING",
        timeframe="4h",
        direction="LONG",
        entry=Decimal("100"),
        stop_loss=Decimal("99"),
        take_profit=Decimal("102"),
        strength="Medium",
        score=60,
        risk_reward_ratio=Decimal("2"),
        reasons=["test reason", "confirm"],
        indicators_snapshot={"ATR_4H": Decimal("1.2")},
        version="3.0",
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )


@pytest.mark.asyncio
async def test_generated_signal_is_persisted_and_counted() -> None:
    dispatcher = EventDispatcher(logger=logging.getLogger("test"))
    metrics = MetricsCollector()
    repository = FakeRepository()

    await register_signal_event_listeners(dispatcher, logging.getLogger("test"), metrics, repository)
    event = SignalGeneratedEvent(user_id=7, signal=_signal(), persist=True)
    await dispatcher.publish(event)

    snapshot = await metrics.snapshot()
    assert event.signal_id == 1
    assert len(repository.items) == 1
    assert snapshot.signal_generations == 1
    assert snapshot.errors == 0


@pytest.mark.asyncio
async def test_generated_signal_without_persist_does_not_write_repo() -> None:
    dispatcher = EventDispatcher(logger=logging.getLogger("test"))
    metrics = MetricsCollector()
    repository = FakeRepository()

    await register_signal_event_listeners(dispatcher, logging.getLogger("test"), metrics, repository)
    event = SignalGeneratedEvent(user_id=7, signal=_signal(), persist=False)
    await dispatcher.publish(event)

    snapshot = await metrics.snapshot()
    assert event.signal_id is None
    assert repository.items == []
    assert snapshot.signal_generations == 1


@pytest.mark.asyncio
async def test_error_event_increments_error_counter() -> None:
    dispatcher = EventDispatcher(logger=logging.getLogger("test"))
    metrics = MetricsCollector()
    repository = FakeRepository()

    await register_signal_event_listeners(dispatcher, logging.getLogger("test"), metrics, repository)
    await dispatcher.publish(ErrorEvent(context="ctx", error="boom", user_id=1, pair="BTC/USDT"))

    snapshot = await metrics.snapshot()
    assert snapshot.errors == 1
