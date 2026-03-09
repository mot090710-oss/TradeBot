"""Shared helpers for swing/scalp signal generation flows."""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from application.use_cases.errors import PairCooldownError, RequestRateLimitError
from core.events import ErrorEvent, EventDispatcher, SignalGeneratedEvent, SignalStoredEvent
from core.rate_limiter import PairCooldownManager, UserRateLimiter
from domain.interfaces.repository import SignalRepository
from domain.models.signal import Signal


def build_reasons(
    reasons: Sequence[str],
    *,
    max_items: int = 6,
    min_items: int = 2,
) -> list[str]:
    """Normalize reason list to stable, deduplicated UI-ready values."""

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in reasons:
        normalized = item.strip()
        if not normalized or normalized in seen:
            continue
        cleaned.append(normalized)
        seen.add(normalized)
        if len(cleaned) == max_items:
            break

    while len(cleaned) < min_items:
        cleaned.append("Сигнал сформирован по базовым условиям стратегии")
    return cleaned


def extract_decimal(
    snapshot: dict[str, Decimal | float | str | int | bool],
    *keys: str,
    default: Decimal = Decimal("0"),
) -> Decimal:
    """Extract first convertible decimal value from snapshot by key list."""

    for key in keys:
        value = snapshot.get(key)
        if isinstance(value, Decimal):
            return value
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return Decimal(str(value))
        if isinstance(value, str):
            try:
                return Decimal(value)
            except Exception:
                continue
    return default


async def enforce_limits(
    *,
    user_id: int,
    pair: str,
    rate_limiter: UserRateLimiter,
    cooldown_manager: PairCooldownManager,
) -> None:
    """Validate per-user rate limits and per-pair cooldown."""

    rate_decision = await rate_limiter.check(user_id)
    if not rate_decision.allowed:
        raise RequestRateLimitError(rate_decision.retry_after_seconds)

    cooldown_decision = await cooldown_manager.check(user_id, pair)
    if not cooldown_decision.allowed:
        raise PairCooldownError(pair, cooldown_decision.retry_after_seconds)


async def persist_signal_via_events(
    *,
    user_id: int,
    signal: Signal,
    persist: bool,
    event_dispatcher: EventDispatcher,
    repository: SignalRepository,
) -> int | None:
    """Publish generated event and ensure signal is persisted once."""

    generated_event = SignalGeneratedEvent(
        user_id=user_id,
        signal=signal,
        persist=persist,
    )
    await event_dispatcher.publish(generated_event)
    signal_id = generated_event.signal_id

    if persist and signal_id is None:
        signal_id = await repository.save_signal(user_id=user_id, signal=signal)
        await event_dispatcher.publish(
            SignalStoredEvent(user_id=user_id, signal_id=signal_id, signal=signal)
        )

    return signal_id


async def publish_use_case_error(
    *,
    event_dispatcher: EventDispatcher,
    context: str,
    error: str,
    user_id: int,
    pair: str,
) -> None:
    """Emit standardized error event for failed signal flow."""

    await event_dispatcher.publish(
        ErrorEvent(context=context, error=error, user_id=user_id, pair=pair)
    )
