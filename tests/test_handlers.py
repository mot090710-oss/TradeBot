"""Tests for key start router handlers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.dto.signal_dto import SignalDTO
from core.metrics import MetricsCollector
from domain.models.signal import Signal
from presentation.fsm.states import SignalFlow
from presentation.handlers import start as start_handlers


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


@dataclass
class FakeState:
    """Lightweight async state stub for handler tests."""

    data: dict[str, object]
    state: object | None = None

    async def get_data(self) -> dict[str, object]:
        return dict(self.data)

    async def set_state(self, state: object) -> None:
        self.state = state

    async def update_data(self, **kwargs: object) -> None:
        self.data.update(kwargs)

    async def clear(self) -> None:
        self.data.clear()


@dataclass
class FakeMessage:
    """Message stub with async answer API."""

    answer: AsyncMock = field(default_factory=AsyncMock)


@dataclass
class FakeCallback:
    """Callback query stub for handler logic."""

    message: FakeMessage
    user_id: int
    answer: AsyncMock = field(default_factory=AsyncMock)

    @property
    def from_user(self) -> SimpleNamespace:
        return SimpleNamespace(id=self.user_id)


@pytest.mark.asyncio
async def test_metrics_handler_outputs_snapshot() -> None:
    message = FakeMessage()
    metrics = MetricsCollector()
    await metrics.increment_request()
    await metrics.increment_signal_generation()

    await start_handlers.metrics_handler(message, metrics)

    assert message.answer.await_count == 1
    await_args = message.answer.await_args
    assert await_args is not None
    text = str(await_args.args[0])
    assert "<b>Metrics</b>" in text
    assert "requests:" in text
    assert "generated:" in text


@pytest.mark.asyncio
async def test_refresh_handler_swing_success_updates_state(monkeypatch: pytest.MonkeyPatch) -> None:
    callback = FakeCallback(message=FakeMessage(), user_id=42)
    state = FakeState(
        data={
            "mode": "SWING",
            "pair": "BTC/USDT",
            "asset_title": "Bitcoin",
        }
    )
    swing_use_case = SimpleNamespace(execute=AsyncMock(return_value=SignalDTO(signal=_signal())))
    scalp_use_case = SimpleNamespace(execute=AsyncMock())
    futures_use_case = SimpleNamespace(execute=AsyncMock())

    monkeypatch.setattr(start_handlers, "show_analysis_progress", AsyncMock())

    await start_handlers.action_refresh_handler(callback, state, swing_use_case, scalp_use_case, futures_use_case)

    swing_use_case.execute.assert_awaited_once_with(user_id=42, pair_raw="BTC/USDT", rr_target=None, position_size=None)
    assert state.state == SignalFlow.CONFIRM
    assert isinstance(state.data.get("signal"), dict)
    assert callback.message.answer.await_count == 1
