"""Domain-level market provider errors."""

from __future__ import annotations


class MarketProviderError(Exception):
    """Base provider failure."""


class MarketTimeoutError(MarketProviderError):
    """Exchange timeout/network issue."""


class SymbolNotFoundError(MarketProviderError):
    """Trading symbol not found."""
