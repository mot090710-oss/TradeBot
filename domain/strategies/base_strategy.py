"""Base classes and contracts for trading strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal

from domain.interfaces.market_provider import MarketDataProvider


class StrategyError(Exception):
    """Base strategy error."""


class InsufficientDataError(StrategyError):
    """Raised when indicator windows cannot be computed."""


class NoSignalError(StrategyError):
    """Raised when strategy conditions are not met."""


@dataclass(slots=True)
class StrategyResult:
    """Raw strategy output before scoring and persistence."""

    pair: str
    timeframe: str
    direction: str
    entry: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    reasons: list[str]
    conditions: dict[str, bool]
    indicators_snapshot: dict[str, Decimal | float | str | int | bool]
    regime_is_flat: bool = False


class BaseStrategy(ABC):
    """Contract for concrete strategy implementations."""

    mode: str

    @abstractmethod
    async def analyze(
        self,
        pair: str,
        market_provider: MarketDataProvider,
        timeframe: str | None = None,
        feature_flags: dict[str, bool] | None = None,
    ) -> StrategyResult:
        """Analyze market data and return raw strategy output."""
