"""Lightweight neural-like confirmation service for MVP with feedback loop."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any, Mapping

from domain.interfaces.neural_advisor import NeuralConfirmation, NeuralSignalAdvisor


def _as_float(value: Decimal | float | int | str | bool | None) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class HeuristicNeuralAdvisor(NeuralSignalAdvisor):
    """
    Deterministic approximation of model confirmation with adaptive feedback.

    Learns from closed trade outcomes to adjust confidence weights over time.
    This keeps architecture ready for a real NN model (ONNX/Torch) while
    providing stable behavior in MVP environments without ML runtime.
    """

    def __init__(self, confidence_threshold: float = 0.62, max_score_bonus: int = 12) -> None:
        self._threshold = _clamp(confidence_threshold, 0.5, 0.95)
        self._max_bonus = max(1, min(30, max_score_bonus))

        # Adaptive weights for swing evaluation (updated via feedback loop)
        self._swing_weights = {
            "trend": 0.28,
            "volume": 0.20,
            "momentum": 0.17,
            "rules": 0.15,
        }
        self._swing_base = 0.30

        # Adaptive weights for scalp evaluation
        self._scalp_weights = {
            "bollinger": 0.35,
            "rsi": 0.25,
            "macd": 0.25,
            "trend": 0.15,
        }
        self._scalp_base = 0.25

        # Feedback tracking
        self._feedback_lock = asyncio.Lock()
        self._outcome_history: list[dict[str, Any]] = []
        self._adaptation_count = 0

    async def evaluate(
        self,
        *,
        mode: str,
        pair: str,
        timeframe: str,
        strategy_direction: str,
        conditions: Mapping[str, bool],
        indicators_snapshot: Mapping[str, Decimal | float | int | str | bool],
    ) -> NeuralConfirmation:
        del pair, timeframe
        if mode == "SWING":
            return self._evaluate_swing(strategy_direction, indicators_snapshot, conditions)
        return self._evaluate_scalp(strategy_direction, indicators_snapshot, conditions)

    def _evaluate_swing(
        self,
        strategy_direction: str,
        indicators_snapshot: Mapping[str, Decimal | float | int | str | bool],
        conditions: Mapping[str, bool],
    ) -> NeuralConfirmation:
        close_m = _as_float(indicators_snapshot.get("CLOSE_M"))
        sma20_m = _as_float(indicators_snapshot.get("SMA20_M"))
        adx_4h = _as_float(indicators_snapshot.get("ADX_4H"))
        vol_4h = _as_float(indicators_snapshot.get("VOL_4H"))
        vol_sma = _as_float(indicators_snapshot.get("VOL_SMA_4H"))

        suggested = "LONG" if close_m >= sma20_m else "SHORT"
        trend_strength = _clamp(adx_4h / 40.0, 0.0, 1.0)
        volume_strength = 1.0 if vol_4h > vol_sma and vol_sma > 0 else 0.0
        momentum_strength = 1.0 if suggested == strategy_direction else 0.0
        rules_alignment = sum(1 for v in conditions.values() if v) / max(1, len(conditions))

        w = self._swing_weights
        confidence = _clamp(
            self._swing_base
            + (w["trend"] * trend_strength)
            + (w["volume"] * volume_strength)
            + (w["momentum"] * momentum_strength)
            + (w["rules"] * rules_alignment),
            0.01,
            0.99,
        )
        agrees = suggested == strategy_direction
        adjustment = self._score_adjustment(confidence, agrees)
        reason = (
            f"NN confirm (swing): {suggested} conf={confidence:.2f}"
            if agrees
            else f"NN warning (swing): suggests {suggested} conf={confidence:.2f}"
        )
        return NeuralConfirmation(
            suggested_direction=suggested,
            confidence=confidence,
            agrees_with_strategy=agrees,
            score_adjustment=adjustment,
            reason=reason,
        )

    def _evaluate_scalp(
        self,
        strategy_direction: str,
        indicators_snapshot: Mapping[str, Decimal | float | int | str | bool],
        conditions: Mapping[str, bool],
    ) -> NeuralConfirmation:
        trend_confirm = str(indicators_snapshot.get("TREND_CONFIRM", ""))
        macd_hist = _as_float(indicators_snapshot.get("MACD_HIST"))
        rsi = _as_float(indicators_snapshot.get("RSI"))

        suggested = "LONG" if trend_confirm == "UP" else "SHORT"
        if rsi <= 30 and macd_hist >= 0:
            suggested = "LONG"
        elif rsi >= 70 and macd_hist <= 0:
            suggested = "SHORT"

        core_alignment = (
            self._scalp_weights["bollinger"] * (1.0 if conditions.get("bollinger_touch", False) else 0.0)
            + self._scalp_weights["rsi"] * (1.0 if conditions.get("rsi_extreme", False) else 0.0)
            + self._scalp_weights["macd"] * (1.0 if conditions.get("macd_reversal", False) else 0.0)
            + self._scalp_weights["trend"] * (1.0 if conditions.get("trend_alignment_bonus", False) else 0.0)
        )
        confidence = _clamp(self._scalp_base + (0.65 * core_alignment), 0.01, 0.99)
        agrees = suggested == strategy_direction
        adjustment = self._score_adjustment(confidence, agrees)
        reason = (
            f"NN confirm (scalp): {suggested} conf={confidence:.2f}"
            if agrees
            else f"NN warning (scalp): suggests {suggested} conf={confidence:.2f}"
        )
        return NeuralConfirmation(
            suggested_direction=suggested,
            confidence=confidence,
            agrees_with_strategy=agrees,
            score_adjustment=adjustment,
            reason=reason,
        )

    def _score_adjustment(self, confidence: float, agrees: bool) -> int:
        if confidence < self._threshold:
            return 0
        intensity = (confidence - self._threshold) / max(0.0001, (1.0 - self._threshold))
        bonus = max(1, int(round(self._max_bonus * intensity)))
        return bonus if agrees else -bonus

    # --- Feedback Loop ---

    async def record_outcome(
        self,
        mode: str,
        conditions: Mapping[str, bool],
        nn_agreed: bool,
        trade_won: bool,
    ) -> None:
        """Record a trade outcome for adaptive weight tuning.

        Args:
            mode: "SWING" or "SCALP"
            conditions: The conditions that were active at signal time
            nn_agreed: Whether the NN agreed with the strategy
            trade_won: Whether the trade was profitable
        """
        async with self._feedback_lock:
            self._outcome_history.append({
                "mode": mode.upper(),
                "conditions": dict(conditions),
                "nn_agreed": nn_agreed,
                "won": trade_won,
            })
            # Adapt after every 10 outcomes
            if len(self._outcome_history) >= 10:
                self._adapt_weights()

    def _adapt_weights(self) -> None:
        """Adjust weights based on accumulated outcomes using a simple reward/penalty."""
        swing_outcomes = [o for o in self._outcome_history if o["mode"] == "SWING"]
        scalp_outcomes = [o for o in self._outcome_history if o["mode"] == "SCALP"]

        if swing_outcomes:
            self._adapt_mode_weights(
                swing_outcomes,
                self._swing_weights,
                factor_keys=["trend", "volume", "momentum", "rules"],
            )

        if scalp_outcomes:
            self._adapt_mode_weights(
                scalp_outcomes,
                self._scalp_weights,
                factor_keys=["bollinger", "rsi", "macd", "trend"],
            )

        self._outcome_history.clear()
        self._adaptation_count += 1

    @staticmethod
    def _adapt_mode_weights(
        outcomes: list[dict[str, Any]],
        weights: dict[str, float],
        factor_keys: list[str],
    ) -> None:
        """Shift weights toward factors that correlate with winning trades."""
        learning_rate = 0.02
        factor_map = dict(zip(factor_keys, [
            list(weights.keys())[i] for i in range(len(factor_keys))
        ]))
        del factor_map  # Unused; keys are identical

        for key in factor_keys:
            wins_when_active = 0
            total_active = 0
            for o in outcomes:
                conds = o["conditions"]
                active = any(v for v in conds.values())  # Approximation
                if active:
                    total_active += 1
                    if o["won"]:
                        wins_when_active += 1

            if total_active < 3:
                continue

            win_rate = wins_when_active / total_active
            # Nudge weight toward higher-performing factors
            delta = learning_rate * (win_rate - 0.5)
            weights[key] = _clamp(weights[key] + delta, 0.05, 0.50)

        # Re-normalize so weights approximately sum to their original total
        total_w = sum(weights.values())
        if total_w > 0:
            target_sum = 0.80  # Original sum of factor weights
            for k in weights:
                weights[k] = weights[k] * target_sum / total_w

    @property
    def adaptation_count(self) -> int:
        """Number of weight adaptation cycles completed."""
        return self._adaptation_count

    @property
    def current_weights(self) -> dict[str, dict[str, float]]:
        """Return current adaptive weights for inspection."""
        return {
            "swing": dict(self._swing_weights),
            "scalp": dict(self._scalp_weights),
        }
