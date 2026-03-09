"""Unit tests for weighted scoring model."""

from __future__ import annotations

from domain.scoring.scorer import SignalScorer


def test_scoring_full_score() -> None:
    scorer = SignalScorer()
    result = scorer.calculate(
        {
            "bollinger_touch": True,
            "rsi_extreme": True,
            "macd_reversal": True,
            "volume_confirmation": True,
            "trend_alignment_bonus": True,
            "rsi_divergence": True,
            "sr_confirmation": True,
            "chop_trending": True,
            "btc_correlation": True,
        },
        regime_is_flat=False,
    )
    assert result.score == 100
    assert result.strength == "High"


def test_scoring_regime_penalty() -> None:
    scorer = SignalScorer()
    result = scorer.calculate(
        {
            "bollinger_touch": True,
            "rsi_extreme": False,
            "macd_reversal": False,
            "volume_confirmation": False,
            "trend_alignment_bonus": False,
            "rsi_divergence": False,
            "sr_confirmation": False,
            "chop_trending": False,
            "btc_correlation": False,
        },
        regime_is_flat=True,
    )
    assert result.score == 0
    assert result.strength == "Low"


def test_scoring_clamps_to_zero() -> None:
    scorer = SignalScorer()
    result = scorer.calculate({}, regime_is_flat=True)
    assert result.score == 0
    assert result.strength == "Low"
