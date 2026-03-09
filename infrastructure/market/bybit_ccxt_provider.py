"""Bybit market data provider via direct public REST klines."""

from __future__ import annotations

import asyncio
import logging
import socket
from typing import Any

import aiohttp
import pandas as pd
from aiohttp.resolver import ThreadedResolver

from core.cache import TTLCache
from core.circuit_breaker import CircuitBreaker, CircuitBreakerOpen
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

    _INTERVALS = {
        "1m": "1",
        "2m": "2",
        "3m": "3",
        "4m": "4",
        "5m": "5",
        "15m": "15",
        "30m": "30",
        "1h": "60",
        "4h": "240",
        "1w": "W",
        "1M": "M",
    }
    _FOREX_PROXY = {
        "EUR/USD": "BTC/USDT",
        "GBP/USD": "ETH/USDT",
        "USD/JPY": "SOL/USDT",
        "AUD/USD": "XRP/USDT",
        "USD/CHF": "ADA/USDT",
        "USD/CAD": "DOGE/USDT",
    }

    def __init__(
        self,
        cache: TTLCache[str, pd.DataFrame],
        gate: AsyncRequestGate,
        metrics: MetricsCollector,
        timeout_seconds: float,
        logger: logging.Logger,
        retries: int = 1,
        cb_failure_threshold: int = 5,
        cb_recovery_timeout: float = 30.0,
    ) -> None:
        self._cache = cache
        self._gate = gate
        self._metrics = metrics
        self._logger = logger
        self._retries = retries
        self._base_urls = ("https://api.bybit.com", "https://api.bytick.com")
        # Keep timeout practical for unstable networks.
        self._timeout = aiohttp.ClientTimeout(total=max(timeout_seconds, 12.0))
        self._session: aiohttp.ClientSession | None = None
        self._session_lock = asyncio.Lock()
        self._circuit_breaker = CircuitBreaker(
            failure_threshold=cb_failure_threshold,
            recovery_timeout=cb_recovery_timeout,
        )

    async def _ensure_session(self) -> aiohttp.ClientSession:
        async with self._session_lock:
            if self._session is None or self._session.closed:
                connector = aiohttp.TCPConnector(
                    resolver=ThreadedResolver(),
                    family=socket.AF_INET,
                )
                self._session = aiohttp.ClientSession(timeout=self._timeout, connector=connector)
            return self._session

    @staticmethod
    def _normalize_pair(pair: str) -> str:
        return pair.strip().upper().replace("-", "/")

    def _resolve_pair(self, pair: str) -> str:
        """Map UI-only forex instruments to liquid crypto proxies for MVP analytics."""

        return self._FOREX_PROXY.get(pair, pair)

    @staticmethod
    def _to_market_symbol(pair: str) -> tuple[str, str]:
        normalized = pair.strip().upper()
        if ":" in normalized:
            # Derivative notation: BTC/USDT:USDT -> linear, BTCUSDT
            base_quote, _settle = normalized.split(":", maxsplit=1)
            if "/" not in base_quote:
                raise SymbolNotFoundError(f"Invalid derivative symbol: {pair}")
            base, quote = base_quote.split("/", maxsplit=1)
            return "linear", f"{base}{quote}"
        if "/" not in normalized:
            raise SymbolNotFoundError(f"Invalid spot symbol: {pair}")
        base, quote = normalized.split("/", maxsplit=1)
        return "spot", f"{base}{quote}"

    def _to_interval(self, timeframe: str) -> str:
        interval = self._INTERVALS.get(timeframe)
        if interval is None:
            raise MarketProviderError(f"Unsupported timeframe for Bybit: {timeframe}")
        return interval

    async def _fetch_klines(
        self,
        *,
        category: str,
        symbol: str,
        timeframe: str,
        limit: int,
    ) -> list[list[str]]:
        session = await self._ensure_session()
        interval = self._to_interval(timeframe)
        params = {
            "category": category,
            "symbol": symbol,
            "interval": interval,
            "limit": str(limit),
        }
        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            for base_url in self._base_urls:
                url = f"{base_url}/v5/market/kline"
                try:
                    async def _request() -> dict[str, Any]:
                        await self._metrics.increment_exchange_request()
                        async with session.get(url, params=params) as response:
                            response.raise_for_status()
                            return await response.json()

                    payload = await self._gate.run(_request)
                    ret_code = int(payload.get("retCode", -1))
                    if ret_code != 0:
                        ret_msg = str(payload.get("retMsg", "unknown error"))
                        # Symbol issues should be user-facing, not infrastructure errors.
                        if "symbol" in ret_msg.lower() or "invalid" in ret_msg.lower():
                            raise SymbolNotFoundError(f"{symbol}: {ret_msg}")
                        raise MarketProviderError(f"Bybit retCode={ret_code}: {ret_msg}")
                    rows = payload.get("result", {}).get("list", [])
                    if not isinstance(rows, list):
                        raise MarketProviderError("Invalid Bybit kline payload")
                    return rows
                except SymbolNotFoundError:
                    raise
                except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                    last_error = exc
                    self._logger.warning("Bybit request timeout host=%s symbol=%s", base_url, symbol)
                    continue
                except MarketProviderError:
                    raise
                except Exception as exc:  # pragma: no cover - defensive path
                    self._logger.exception("Unexpected provider error: %s", exc)
                    raise MarketProviderError(str(exc)) from exc
            if attempt < self._retries:
                await asyncio.sleep(0.35)
        raise MarketTimeoutError("bybit GET https://api.bybit.com/v5/market/kline") from last_error

    async def symbol_exists(self, pair: str) -> bool:
        normalized = self._normalize_pair(pair)
        resolved = self._resolve_pair(normalized)
        category, symbol = self._to_market_symbol(resolved)
        try:
            async def _probe() -> list[list[str]]:
                return await self._fetch_klines(
                    category=category,
                    symbol=symbol,
                    timeframe="1m",
                    limit=1,
                )

            rows = await self._circuit_breaker.call(_probe)
            return len(rows) > 0
        except SymbolNotFoundError:
            return False
        except CircuitBreakerOpen as exc:
            self._logger.warning("Circuit breaker open for Bybit, retry_after=%.1fs", exc.retry_after)
            raise MarketTimeoutError("Circuit breaker open for Bybit API") from exc

    async def get_ohlcv(self, pair: str, timeframe: str, limit: int) -> pd.DataFrame:
        normalized = self._normalize_pair(pair)
        resolved = self._resolve_pair(normalized)
        cache_key = f"{normalized}:{timeframe}:{limit}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return cached.copy(deep=True)

        category, symbol = self._to_market_symbol(resolved)

        try:
            async def _fetch() -> list[list[str]]:
                return await self._fetch_klines(
                    category=category,
                    symbol=symbol,
                    timeframe=timeframe,
                    limit=limit,
                )

            rows = await self._circuit_breaker.call(_fetch)
        except CircuitBreakerOpen as exc:
            self._logger.warning("Circuit breaker open for Bybit, retry_after=%.1fs", exc.retry_after)
            raise MarketTimeoutError("Circuit breaker open for Bybit API") from exc

        if not rows:
            raise MarketProviderError(f"No OHLCV data returned for {normalized} {timeframe}")

        parsed: list[list[float]] = []
        # Bybit returns descending list, newest first.
        for row in reversed(rows):
            parsed.append(
                [
                    float(row[0]),
                    float(row[1]),
                    float(row[2]),
                    float(row[3]),
                    float(row[4]),
                    float(row[5]),
                ]
            )
        frame = pd.DataFrame(
            parsed,
            columns=["timestamp", "open", "high", "low", "close", "volume"],
        )
        await self._cache.set(cache_key, frame)
        return frame.copy(deep=True)

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
