"""Multi-source market provider that routes requests to the right backend.

Crypto pairs  → Bybit (or Binance)
Forex / OTC   → MetaTrader 5  (if enabled)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import pandas as pd

from domain.interfaces.market_errors import SymbolNotFoundError
from domain.interfaces.market_provider import MarketDataProvider

if TYPE_CHECKING:
    from infrastructure.market.bybit_ccxt_provider import BybitCcxtMarketProvider
    from infrastructure.market.mt5_provider import MT5MarketProvider


# Common Forex pairs
_FOREX_MAJORS = frozenset({
    "EUR/USD", "GBP/USD", "USD/JPY", "AUD/USD", "USD/CHF", "USD/CAD",
    "NZD/USD", "EUR/GBP", "EUR/JPY", "GBP/JPY", "AUD/JPY", "CHF/JPY",
    "EUR/AUD", "EUR/CAD", "GBP/AUD", "GBP/CAD", "AUD/NZD", "EUR/NZD",
})

# Metals / Commodities that MT5 knows (without "/")
_MT5_COMMODITIES = frozenset({
    "XAUUSD", "XAGUSD", "XAUEUR",
})


def _is_forex_pair(pair: str) -> bool:
    """Return True if the pair is a Forex / OTC / commodity symbol for MT5."""
    normalised = pair.upper().replace(" ", "")
    # OTC symbols always go to MT5
    if "-OTC" in normalised:
        return True
    if normalised in _FOREX_MAJORS:
        return True
    stripped = normalised.replace("/", "")
    if stripped in _MT5_COMMODITIES:
        return True
    # General heuristic: if it has "/" and neither side is a crypto ticker
    if "/" in normalised:
        base, quote = normalised.split("/", 1)
        crypto_tickers = {"BTC", "ETH", "SOL", "XRP", "ADA", "DOGE", "BNB",
                          "AVAX", "DOT", "LINK", "MATIC", "SHIB", "LTC",
                          "UNI", "ATOM", "FIL", "APT", "OP", "ARB", "SUI",
                          "NEAR", "TRX", "PEPE", "WIF", "BONK", "FET",
                          "RENDER", "INJ", "SEI", "TIA", "JUP", "WLD"}
        if base not in crypto_tickers and quote not in {"USDT", "BUSD", "USDC"}:
            return True
    return False


class MultiMarketProvider(MarketDataProvider):
    """Routes ``get_ohlcv`` / ``symbol_exists`` to the correct backend.

    If MT5 is not available, all requests go to the crypto provider.
    """

    def __init__(
        self,
        crypto_provider: BybitCcxtMarketProvider,
        mt5_provider: MT5MarketProvider | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._crypto = crypto_provider
        self._mt5 = mt5_provider
        self._log = logger or logging.getLogger(__name__)

    def _pick(self, pair: str) -> MarketDataProvider:
        if self._mt5 is not None and _is_forex_pair(pair):
            return self._mt5
        return self._crypto

    async def symbol_exists(self, pair: str) -> bool:
        provider = self._pick(pair)
        try:
            return await provider.symbol_exists(pair)
        except Exception:
            # Fallback: try the other provider
            other = self._mt5 if provider is self._crypto else self._crypto
            if other is not None:
                try:
                    return await other.symbol_exists(pair)
                except Exception:
                    pass
            return False

    async def get_ohlcv(
        self, pair: str, timeframe: str, limit: int = 200
    ) -> pd.DataFrame:
        provider = self._pick(pair)
        try:
            return await provider.get_ohlcv(pair=pair, timeframe=timeframe, limit=limit)
        except SymbolNotFoundError:
            # Try the other provider before giving up
            other = self._mt5 if provider is self._crypto else self._crypto
            if other is not None:
                return await other.get_ohlcv(pair=pair, timeframe=timeframe, limit=limit)
            raise

    async def close(self) -> None:
        await self._crypto.close()
        if self._mt5 is not None:
            await self._mt5.close()
