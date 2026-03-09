"""Bybit market data provider powered by ccxt async client."""

from __future__ import annotations

import asyncio
import logging

import ccxt.async_support as ccxt_async
import pandas as pd

from core.cache import TTLCache
from core.concurrency import AsyncRequestGate
from core.metrics import MetricsCollector
from domain.interfaces.market_errors import (
    MarketProviderError,
    MarketTimeoutError,
    SymbolNotFoundError,
)
from domain.interfaces.market_provider import MarketDataProvider


class BybitCcxtMarketProvider(MarketDataProvider):
    """Market provider with cache, concurrency limit and retry for Bybit."""

    def __init__(
        self,
        cache: TTLCache[str, pd.DataFrame],
        gate: AsyncRequestGate,
        metrics: MetricsCollector,
        timeout_seconds: float,
        logger: logging.Logger,
        retries: int = 1,
    ) -> None:
        self._cache = cache
        self._gate = gate
        self._metrics = metrics
        self._logger = logger
        self._retries = retries
        self._exchange = ccxt_async.bybit(
            {
                "enableRateLimit": True,
                "timeout": int(timeout_seconds * 1000),
                "options": {"adjustForTimeDifference": True},
            }
        )
        self._markets_loaded = False
        self._markets_lock = asyncio.Lock()

    @staticmethod
    def _normalize_pair(pair: str) -> str:
        normalized = pair.strip().upper()
        normalized = normalized.replace("-", "/")
        return normalized

    async def _ensure_markets_loaded(self) -> None:
        async with self._markets_lock:
            if self._markets_loaded:
                return
            await self._gate.run(self._exchange.load_markets)
            self._markets_loaded = True

    async def symbol_exists(self, pair: str) -> bool:
        symbol = self._normalize_pair(pair)
        await self._ensure_markets_loaded()
        return symbol in self._exchange.markets

    async def get_ohlcv(self, pair: str, timeframe: str, limit: int) -> pd.DataFrame:
        symbol = self._normalize_pair(pair)
        cache_key = f"{symbol}:{timeframe}:{limit}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return cached.copy(deep=True)

        await self._ensure_markets_loaded()
        if symbol not in self._exchange.markets:
            raise SymbolNotFoundError(f"Unknown symbol: {symbol}")

        async def _fetch() -> list[list[float]]:
            await self._metrics.increment_exchange_request()
            return await self._exchange.fetch_ohlcv(symbol=symbol, timeframe=timeframe, limit=limit)

        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                rows = await self._gate.run(_fetch)
                if not rows:
                    raise MarketProviderError(f"No OHLCV data returned for {symbol} {timeframe}")
                frame = pd.DataFrame(
                    rows,
                    columns=["timestamp", "open", "high", "low", "close", "volume"],
                )
                await self._cache.set(cache_key, frame)
                return frame.copy(deep=True)
            except (ccxt_async.RequestTimeout, ccxt_async.NetworkError) as exc:
                last_error = exc
                if attempt < self._retries:
                    await asyncio.sleep(0.2)
                    continue
                raise MarketTimeoutError(str(exc)) from exc
            except ccxt_async.BadSymbol as exc:
                raise SymbolNotFoundError(str(exc)) from exc
            except Exception as exc:  # pragma: no cover - defensive path
                self._logger.exception("Unexpected provider error: %s", exc)
                raise MarketProviderError(str(exc)) from exc

        raise MarketTimeoutError(str(last_error) if last_error else "unknown timeout")

    async def close(self) -> None:
        await self._exchange.close()
