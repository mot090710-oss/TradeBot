"""MetaTrader 5 market data provider for Forex, Stocks, Indices, Commodities."""

from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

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

try:
    import MetaTrader5 as mt5  # type: ignore[import-untyped]

    _MT5_AVAILABLE = True
except ImportError:
    _MT5_AVAILABLE = False
    mt5 = None  # type: ignore[assignment]


# Mapping from bot timeframes to MT5 timeframe constants.
_TIMEFRAME_MAP: dict[str, int] = {}


def _init_timeframe_map() -> None:
    """Populate the timeframe mapping once MT5 is importable."""
    global _TIMEFRAME_MAP
    if not _MT5_AVAILABLE or _TIMEFRAME_MAP:
        return
    _TIMEFRAME_MAP.update(
        {
            "1m": mt5.TIMEFRAME_M1,
            "2m": mt5.TIMEFRAME_M2,
            "3m": mt5.TIMEFRAME_M3,
            "4m": mt5.TIMEFRAME_M4,
            "5m": mt5.TIMEFRAME_M5,
            "15m": mt5.TIMEFRAME_M15,
            "30m": mt5.TIMEFRAME_M30,
            "1h": mt5.TIMEFRAME_H1,
            "4h": mt5.TIMEFRAME_H4,
            "1w": mt5.TIMEFRAME_W1,
            "1M": mt5.TIMEFRAME_MN1,
        }
    )


# Normalisation helpers: the user may type "EUR/USD" but MT5 wants "EURUSD".
# OTC symbols need a "pko" suffix for the broker terminal.

_OTC_SPECIAL_MAP: dict[str, str] = {
    "BTCUSD-OTC": "BTCUSDpko",
}


def _normalise_symbol(pair: str) -> str:
    """Convert bot-internal symbol to MT5 terminal symbol.

    'EUR/USD'    → 'EURUSD'
    'EURUSD-OTC' → 'EURUSD-OTCpko'
    'BTCUSD-OTC' → 'BTCUSDpko'  (special case)
    """
    clean = pair.replace("/", "").replace(" ", "").upper()
    if clean in _OTC_SPECIAL_MAP:
        return _OTC_SPECIAL_MAP[clean]
    if clean.endswith("-OTC"):
        return clean + "pko"
    return clean


class MT5MarketProvider(MarketDataProvider):
    """Market provider that fetches OHLCV data from MetaTrader 5 terminal.

    Requirements
    ------------
    1. ``pip install MetaTrader5``
    2. MT5 terminal must be installed and running on the same machine.
    3. An active (demo or real) account must be logged in inside the terminal.
    """

    def __init__(
        self,
        cache: TTLCache[str, pd.DataFrame],
        gate: AsyncRequestGate,
        metrics: MetricsCollector,
        logger: logging.Logger,
        mt5_path: str | None = None,
        login: int | None = None,
        password: str | None = None,
        server: str | None = None,
    ) -> None:
        self._cache = cache
        self._gate = gate
        self._metrics = metrics
        self._logger = logger
        self._mt5_path = mt5_path
        self._login = login
        self._password = password
        self._server = server
        self._initialized = False
        # Single-thread executor: MT5 COM objects are apartment-threaded.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mt5")

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def _ensure_init(self) -> None:
        """Lazily initialise the MT5 connection (thread-safe via asyncio).

        Strategy:
        1. Try with full credentials from .env.
        2. If auth fails (-6), try connecting to the already-running terminal
           without credentials (it will reuse the active session).
        3. Retry up to 5 times with increasing delay.
        """
        if self._initialized:
            return
        if not _MT5_AVAILABLE:
            raise MarketProviderError(
                "MetaTrader5 не установлен. Выполните: pip install MetaTrader5"
            )

        loop = asyncio.get_running_loop()

        def _init_with_creds() -> tuple[bool, tuple[int, str]]:
            kwargs: dict[str, Any] = {}
            if self._mt5_path:
                kwargs["path"] = self._mt5_path
            if self._login is not None:
                kwargs["login"] = self._login
            if self._password:
                kwargs["password"] = self._password
            if self._server:
                kwargs["server"] = self._server
            ok = mt5.initialize(**kwargs)
            err = mt5.last_error() if not ok else (0, "")
            return ok, err

        def _init_bare() -> tuple[bool, tuple[int, str]]:
            """Connect to an already-running terminal without credentials."""
            kwargs: dict[str, Any] = {}
            if self._mt5_path:
                kwargs["path"] = self._mt5_path
            ok = mt5.initialize(**kwargs)
            err = mt5.last_error() if not ok else (0, "")
            return ok, err

        last_err = (0, "")
        for attempt in range(5):
            # First try with full credentials
            ok, last_err = await loop.run_in_executor(self._executor, _init_with_creds)
            if ok:
                break

            # If authorization failed, try bare init (reuse running terminal)
            if last_err[0] == -6:
                self._logger.info(
                    "MT5 auth failed, trying bare init (reuse running terminal)..."
                )
                ok, bare_err = await loop.run_in_executor(self._executor, _init_bare)
                if ok:
                    self._logger.info("MT5 bare init succeeded (reusing terminal session)")
                    break
                last_err = bare_err

            delay = 3 * (attempt + 1)
            self._logger.warning(
                "MT5 init attempt %d/5 failed: [%d] %s, retrying in %ds...",
                attempt + 1, last_err[0], last_err[1], delay,
            )
            await asyncio.sleep(delay)

        if not ok:
            raise MarketProviderError(
                f"MT5 initialize() failed: [{last_err[0]}] {last_err[1]}"
            )
        _init_timeframe_map()
        self._initialized = True
        self._logger.info("MT5 provider initialised successfully")

    async def close(self) -> None:
        """Shutdown the MT5 connection."""
        if self._initialized and _MT5_AVAILABLE:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(self._executor, mt5.shutdown)
            self._initialized = False
            self._logger.info("MT5 provider shut down")
        self._executor.shutdown(wait=False)

    async def discover_available_otc(self, symbols: list[str]) -> set[str]:
        """Check which OTC symbols actually have data on the server.

        Returns the subset of *symbols* for which MT5 returns at least one
        candle.  Safe to call at startup — runs in the MT5 executor thread.
        """
        await self._ensure_init()
        loop = asyncio.get_running_loop()

        def _check_all() -> set[str]:
            available: set[str] = set()
            for bot_sym in symbols:
                mt5_sym = _normalise_symbol(bot_sym)
                mt5.symbol_select(mt5_sym, True)
                rates = mt5.copy_rates_from_pos(mt5_sym, mt5.TIMEFRAME_M1, 0, 1)
                if rates is not None and len(rates) > 0:
                    available.add(bot_sym)
            return available

        try:
            return await asyncio.wait_for(
                loop.run_in_executor(self._executor, _check_all),
                timeout=60.0,
            )
        except Exception as exc:
            self._logger.warning("discover_available_otc failed: %s", exc)
            return set(symbols)  # fallback: show all

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def symbol_exists(self, pair: str) -> bool:
        """Check if symbol is available in the MT5 terminal Market Watch."""
        await self._ensure_init()
        symbol = _normalise_symbol(pair)
        loop = asyncio.get_running_loop()

        def _check() -> bool:
            info = mt5.symbol_info(symbol)
            if info is None:
                # Try to select the symbol (add to Market Watch)
                if not mt5.symbol_select(symbol, True):
                    return False
                info = mt5.symbol_info(symbol)
            return info is not None

        try:
            async with self._gate._sem:
                return await asyncio.wait_for(
                    loop.run_in_executor(self._executor, _check),
                    timeout=15.0,
                )
        except asyncio.TimeoutError:
            self._logger.warning("symbol_exists(%s → %s) timed out", pair, symbol)
            return False
        except Exception:
            self._logger.warning("symbol_exists(%s → %s) error", pair, symbol, exc_info=True)
            return False

    async def get_ohlcv(
        self,
        pair: str,
        timeframe: str,
        limit: int = 200,
    ) -> pd.DataFrame:
        """Fetch OHLCV candles from the MT5 terminal.

        Returns a DataFrame with columns:
        ``timestamp``, ``open``, ``high``, ``low``, ``close``, ``volume``
        sorted oldest-first (ascending time).
        """
        await self._ensure_init()

        symbol = _normalise_symbol(pair)
        mt5_tf = _TIMEFRAME_MAP.get(timeframe)
        if mt5_tf is None:
            raise MarketProviderError(
                f"Таймфрейм '{timeframe}' не поддерживается MT5-провайдером"
            )

        cache_key = f"mt5:{symbol}:{timeframe}:{limit}"
        cached = await self._cache.get(cache_key)
        if cached is not None:
            return cached

        loop = asyncio.get_running_loop()

        def _fetch() -> Any:
            # Ensure the symbol is selected in Market Watch
            mt5.symbol_select(symbol, True)
            rates = mt5.copy_rates_from_pos(symbol, mt5_tf, 0, limit)
            return rates

        # Retry once if first fetch returns no data (symbol may need a moment
        # to appear in Market Watch after symbol_select).
        last_rates: Any = None
        for _attempt in range(2):
            try:
                async with self._gate._sem:
                    await self._metrics.increment_exchange_request()
                    last_rates = await asyncio.wait_for(
                        loop.run_in_executor(self._executor, _fetch),
                        timeout=15.0,
                    )
            except asyncio.TimeoutError:
                await self._metrics.increment_error()
                raise MarketTimeoutError(f"MT5 timeout при получении {symbol} {timeframe}")
            if last_rates is not None and len(last_rates) > 0:
                break
            await asyncio.sleep(1)
        rates = last_rates

        if rates is None or len(rates) == 0:
            code, msg = mt5.last_error()
            if code in (-2, 4301):  # Symbol not found
                raise SymbolNotFoundError(f"Символ {symbol} не найден в MT5")
            raise MarketProviderError(
                f"MT5 не вернул данные для {symbol}: [{code}] {msg}"
            )

        df = pd.DataFrame(rates)
        # MT5 returns columns: time, open, high, low, close, tick_volume, spread, real_volume
        df = df.rename(columns={"time": "timestamp", "tick_volume": "volume"})
        df = df[["timestamp", "open", "high", "low", "close", "volume"]]
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="s", utc=True)

        await self._cache.set(cache_key, df)
        return df
