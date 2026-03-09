"""Domain contract for neural confirmation of indicator-based signals."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import Mapping


@dataclass(frozen=True, slots=True)
class NeuralConfirmation:
    """Neural advisor output used as additional confirmation signal."""

    suggested_direction: str
    confidence: float
    agrees_with_strategy: bool
    score_adjustment: int
    reason: str


class NeuralSignalAdvisor(ABC):
    """Contract for model-backed confirmation of strategy direction."""

    @abstractmethod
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
        """Return neural confirmation for an indicator-based signal."""
