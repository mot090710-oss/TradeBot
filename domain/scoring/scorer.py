"""Weighted scoring model for signal confidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(slots=True, frozen=True)
class ScoreResult:
    """Scoring output for signal confidence."""

    score: int
    strength: str


class SignalScorer:
    """Implements 0..100 weighted model from product requirements."""

    DEFAULT_WEIGHTS = {
        "bollinger_touch": 15,
        "rsi_extreme": 15,
        "macd_reversal": 15,
        "volume_confirmation": 8,
        "trend_alignment_bonus": 12,
        "rsi_divergence": 15,
        "sr_confirmation": 8,
        "chop_trending": 5,
        "btc_correlation": 7,
    }
    DEFAULT_REGIME_PENALTY = 15

    def __init__(self, settings: object | None = None) -> None:
        self.WEIGHTS = {
            "bollinger_touch": getattr(settings, "scoring_bollinger_w", 15),
            "rsi_extreme": getattr(settings, "scoring_rsi_w", 15),
            "macd_reversal": getattr(settings, "scoring_macd_w", 15),
            "volume_confirmation": getattr(settings, "scoring_volume_w", 8),
            "trend_alignment_bonus": getattr(settings, "scoring_trend_w", 12),
            "rsi_divergence": getattr(settings, "scoring_divergence_w", 15),
            "sr_confirmation": getattr(settings, "scoring_sr_w", 8),
            "chop_trending": getattr(settings, "scoring_chop_w", 5),
            "btc_correlation": getattr(settings, "scoring_btc_w", 7),
        }
        self.REGIME_PENALTY = getattr(settings, "scoring_regime_penalty", 15)

    def calculate(self, conditions: Mapping[str, bool], regime_is_flat: bool) -> ScoreResult:
        total = 0
        for key, weight in self.WEIGHTS.items():
            if conditions.get(key, False):
                total += weight
        if regime_is_flat:
            total -= self.REGIME_PENALTY

        score = max(0, min(100, int(total)))
        return ScoreResult(score=score, strength=self.strength_for_score(score))

    def strength_for_score(self, score: int) -> str:
        """Public helper to map adjusted score to strength."""

        return self._strength(score)

    @staticmethod
    def _strength(score: int) -> str:
        if score < 45:
            return "Low"
        if score < 75:
            return "Medium"
        return "High"

