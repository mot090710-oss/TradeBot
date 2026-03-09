"""Use-case orchestration for futures (position) signal generation."""

from __future__ import annotations

import logging
from decimal import Decimal
from time import perf_counter

from application.dto.signal_dto import SignalDTO
from application.use_cases.errors import (
    IndicatorDataError,
    MarketUnavailableError,
    RiskValidationError,
    TickerNotFoundError,
)
from application.use_cases.risk_rules import validate_risk_rules
from application.use_cases.signal_generation_common import (
    build_reasons,
    enforce_limits,
    extract_decimal,
    persist_signal_via_events,
    publish_use_case_error,
)
from application.use_cases.validators import normalize_pair
from config import Settings
from core.events import EventDispatcher
from core.metrics import MetricsCollector
from core.rate_limiter import PairCooldownManager, UserRateLimiter
from domain.interfaces.clock import Clock
from domain.interfaces.market_errors import MarketTimeoutError, SymbolNotFoundError
from domain.interfaces.market_provider import MarketDataProvider
from domain.interfaces.neural_advisor import NeuralSignalAdvisor
from domain.interfaces.repository import SignalRepository
from domain.models.signal import Signal
from domain.scoring.scorer import SignalScorer
from domain.strategies.base_strategy import InsufficientDataError
from domain.strategies.position_strategy import PositionStrategy

HUNDRED = Decimal("100")


def _adjust_futures_risk_levels(
    *,
    entry: Decimal,
    stop_loss: Decimal,
    take_profit: Decimal,
    direction: str,
    min_sl_pct: Decimal,
    min_rr: Decimal,
    rr_target: Decimal | None,
) -> tuple[Decimal, Decimal, list[str]]:
    """Expand SL/TP distances for futures when configured risk floors are stricter than ATR."""

    notes: list[str] = []
    sl_distance = abs(entry - stop_loss)
    min_sl_distance = (entry * min_sl_pct) / HUNDRED
    if sl_distance < min_sl_distance:
        sl_distance = min_sl_distance
        stop_loss = entry - sl_distance if direction == "LONG" else entry + sl_distance
        notes.append(f"SL автоматически расширен до {min_sl_pct}% от цены входа")

    effective_rr = max(min_rr, rr_target) if rr_target is not None else min_rr
    tp_distance = abs(take_profit - entry)
    target_tp_distance = sl_distance * effective_rr
    if rr_target is not None:
        take_profit = entry + target_tp_distance if direction == "LONG" else entry - target_tp_distance
        notes.append(f"TP установлен по выбранному R/R 1:{effective_rr}")
    elif tp_distance < target_tp_distance:
        take_profit = entry + target_tp_distance if direction == "LONG" else entry - target_tp_distance
        notes.append(f"TP автоматически скорректирован под минимальный R/R {effective_rr}")

    return stop_loss, take_profit, notes


def _position_stats(
    *,
    position_size: Decimal,
    entry: Decimal,
    stop_loss: Decimal,
    take_profit: Decimal,
) -> tuple[Decimal, Decimal, Decimal]:
    """Return qty, estimated loss and estimated profit in quote currency."""

    qty = position_size / entry
    est_loss = qty * abs(entry - stop_loss)
    est_profit = qty * abs(take_profit - entry)
    return qty, est_loss, est_profit


class GenerateFuturesSignalUseCase:
    """Generates, scores and persists futures/position signals."""

    def __init__(
        self,
        market_provider: MarketDataProvider,
        repository: SignalRepository,
        strategy: PositionStrategy,
        scorer: SignalScorer,
        clock: Clock,
        rate_limiter: UserRateLimiter,
        cooldown_manager: PairCooldownManager,
        settings: Settings,
        event_dispatcher: EventDispatcher,
        metrics: MetricsCollector,
        logger: logging.Logger,
        neural_advisor: NeuralSignalAdvisor | None = None,
    ) -> None:
        self._market_provider = market_provider
        self._repository = repository
        self._strategy = strategy
        self._scorer = scorer
        self._clock = clock
        self._rate_limiter = rate_limiter
        self._cooldown = cooldown_manager
        self._settings = settings
        self._events = event_dispatcher
        self._metrics = metrics
        self._logger = logger
        self._neural_advisor = neural_advisor

    async def execute(
        self,
        user_id: int,
        pair_raw: str,
        save_signal: bool = True,
        rr_target: Decimal | None = None,
        position_size: Decimal | None = None,
    ) -> SignalDTO:
        start = perf_counter()
        await self._metrics.increment_request()

        pair = normalize_pair(pair_raw, max_len=self._settings.max_input_len)
        await enforce_limits(
            user_id=user_id,
            pair=pair,
            rate_limiter=self._rate_limiter,
            cooldown_manager=self._cooldown,
        )

        try:
            exists = await self._market_provider.symbol_exists(pair)
        except MarketTimeoutError as exc:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error=f"market_timeout:{exc}",
                user_id=user_id,
                pair=pair,
            )
            raise MarketUnavailableError("timeout") from exc
        if not exists:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error="futures_symbol_not_found",
                user_id=user_id,
                pair=pair,
            )
            raise TickerNotFoundError(pair)

        try:
            strategy_result = await self._strategy.analyze(
                pair=pair,
                market_provider=self._market_provider,
                feature_flags={
                    "adx_filter": self._settings.ff_adx_filter,
                    "volume_filter": self._settings.ff_volume_filter,
                },
            )
            score_result = self._scorer.calculate(
                conditions=strategy_result.conditions,
                regime_is_flat=strategy_result.regime_is_flat,
            )
            final_score = score_result.score
            final_strength = score_result.strength

            stop_loss, take_profit, risk_notes = _adjust_futures_risk_levels(
                entry=strategy_result.entry,
                stop_loss=strategy_result.stop_loss,
                take_profit=strategy_result.take_profit,
                direction=strategy_result.direction,
                min_sl_pct=self._settings.risk_min_sl_pct,
                min_rr=self._settings.risk_min_rr,
                rr_target=rr_target,
            )

            atr_value = extract_decimal(strategy_result.indicators_snapshot, "ATR_D", "ATR")
            rr = validate_risk_rules(
                entry=strategy_result.entry,
                stop_loss=stop_loss,
                take_profit=take_profit,
                atr=atr_value,
                min_sl_pct=self._settings.risk_min_sl_pct,
                min_rr=self._settings.risk_min_rr,
                min_atr_pct=self._settings.risk_min_atr_pct,
            )

            snapshot = dict(strategy_result.indicators_snapshot)
            reasons_extra = list(risk_notes)
            if self._settings.ff_neural_confirmation and self._neural_advisor is not None:
                try:
                    neural = await self._neural_advisor.evaluate(
                        mode="FUTURES",
                        pair=pair,
                        timeframe=strategy_result.timeframe,
                        strategy_direction=strategy_result.direction,
                        conditions=strategy_result.conditions,
                        indicators_snapshot=snapshot,
                    )
                    final_score = max(0, min(100, final_score + neural.score_adjustment))
                    final_strength = self._scorer.strength_for_score(final_score)
                    reasons_extra.append(neural.reason)
                    snapshot["NN_CONFIDENCE"] = round(neural.confidence, 4)
                    snapshot["NN_SUGGESTED"] = neural.suggested_direction
                    snapshot["NN_AGREES"] = neural.agrees_with_strategy
                    snapshot["NN_SCORE_DELTA"] = neural.score_adjustment
                except Exception as exc:  # pragma: no cover - defensive
                    self._logger.warning("Neural advisor failed futures pair=%s err=%s", pair, exc)
            if rr_target is not None:
                snapshot["RR_TARGET"] = rr_target
            if position_size is not None and position_size > 0:
                qty, est_loss, est_profit = _position_stats(
                    position_size=position_size,
                    entry=strategy_result.entry,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                )
                snapshot["POSITION_SIZE"] = position_size
                snapshot["POSITION_QTY"] = qty
                snapshot["EST_LOSS"] = est_loss
                snapshot["EST_PROFIT"] = est_profit
                reasons_extra.append(
                    f"Размер позиции {position_size.quantize(Decimal('0.01'))} учтен "
                    f"(риск ≈ {est_loss.quantize(Decimal('0.01'))})"
                )

            reasons = build_reasons(strategy_result.reasons + reasons_extra)
            signal = Signal(
                pair=pair,
                mode="FUTURES",
                timeframe=strategy_result.timeframe,
                direction=strategy_result.direction,
                entry=strategy_result.entry,
                stop_loss=stop_loss,
                take_profit=take_profit,
                strength=final_strength,
                score=final_score,
                risk_reward_ratio=rr,
                reasons=reasons,
                indicators_snapshot=snapshot,
                version="3.0",
                created_at=self._clock.now(),
            )
            signal.validate()

            signal_id = await persist_signal_via_events(
                user_id=user_id,
                signal=signal,
                persist=save_signal,
                event_dispatcher=self._events,
                repository=self._repository,
            )

            elapsed_ms = (perf_counter() - start) * 1000
            await self._metrics.record_signal_latency(elapsed_ms)
            self._logger.info(
                "Futures signal generated user_id=%s pair=%s score=%s latency_ms=%.2f",
                user_id,
                pair,
                signal.score,
                elapsed_ms,
            )
            return SignalDTO(signal=signal, signal_id=signal_id)
        except SymbolNotFoundError as exc:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error=f"symbol_not_found:{exc}",
                user_id=user_id,
                pair=pair,
            )
            raise TickerNotFoundError(pair) from exc
        except MarketTimeoutError as exc:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error=f"market_timeout:{exc}",
                user_id=user_id,
                pair=pair,
            )
            raise MarketUnavailableError("timeout") from exc
        except InsufficientDataError as exc:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error=f"insufficient_data:{exc}",
                user_id=user_id,
                pair=pair,
            )
            raise IndicatorDataError(str(exc)) from exc
        except RiskValidationError:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error="risk_validation_failed",
                user_id=user_id,
                pair=pair,
            )
            raise
        except Exception as exc:
            await publish_use_case_error(
                event_dispatcher=self._events,
                context="generate_futures_signal",
                error=f"unexpected:{exc}",
                user_id=user_id,
                pair=pair,
            )
            raise
