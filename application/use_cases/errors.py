"""Typed errors for user-facing use-case failures."""

from __future__ import annotations


class UseCaseError(Exception):
    """Base use-case exception."""


class InvalidTickerError(UseCaseError):
    """Ticker format is invalid."""


class TickerNotFoundError(UseCaseError):
    """Ticker is absent on exchange."""


class RequestRateLimitError(UseCaseError):
    """Too many user requests."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("rate_limit")
        self.retry_after_seconds = retry_after_seconds


class PairCooldownError(UseCaseError):
    """Per-pair cooldown is active."""

    def __init__(self, pair: str, retry_after_seconds: int) -> None:
        super().__init__("cooldown")
        self.pair = pair
        self.retry_after_seconds = retry_after_seconds


class MarketUnavailableError(UseCaseError):
    """Exchange timeout/network errors."""


class IndicatorDataError(UseCaseError):
    """Strategy cannot calculate indicators due to data quality."""


class RiskValidationError(UseCaseError):
    """Risk constraints were violated."""
