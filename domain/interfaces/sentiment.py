"""Domain contract for market sentiment analysis."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SentimentResult:
    """Aggregated sentiment signal."""

    label: str  # "BULLISH" | "BEARISH" | "NEUTRAL"
    score: float  # -1.0 (extreme fear) .. +1.0 (extreme greed)
    components: dict[str, float]  # individual factor scores
    summary: str  # human-readable summary


class SentimentAnalyzer(ABC):
    """Contract for sentiment analysis providers."""

    @abstractmethod
    async def analyze(self, pair: str) -> SentimentResult:
        """Return aggregated sentiment for a trading pair."""
