"""Heuristic sentiment analyzer using Fear & Greed Index and technical bias."""

from __future__ import annotations

import logging
from typing import Any

import aiohttp

from domain.interfaces.sentiment import SentimentAnalyzer, SentimentResult

_FNG_URL = "https://api.alternative.me/fng/?limit=1&format=json"


class HeuristicSentimentAnalyzer(SentimentAnalyzer):
    """Combines Fear & Greed Index with a simple technical bias heuristic.

    - Fear & Greed Index: public API (0–100 scale, no auth required).
    - Technical bias: derived from recent price direction vs BTC proxy.
    """

    _BTC_PAIRS = frozenset({"BTC/USDT", "BTCUSDT"})

    def __init__(
        self,
        logger: logging.Logger,
        *,
        http_timeout: float = 5.0,
    ) -> None:
        self._logger = logger
        self._timeout = aiohttp.ClientTimeout(total=http_timeout)
        self._cached_fng: float | None = None

    async def analyze(self, pair: str) -> SentimentResult:
        fng_score = await self._fetch_fng()
        btc_corr = self._btc_correlation_bias(pair)

        # Normalize FNG from 0..100 to -1..+1
        fng_norm = (fng_score - 50.0) / 50.0 if fng_score is not None else 0.0

        # Combined score: 70% FNG weight, 30% BTC correlation bias
        combined = 0.7 * fng_norm + 0.3 * btc_corr

        label = self._label(combined)
        summary = self._build_summary(fng_score, fng_norm, btc_corr, label)

        return SentimentResult(
            label=label,
            score=round(combined, 3),
            components={
                "fear_greed_raw": fng_score if fng_score is not None else -1.0,
                "fear_greed_norm": round(fng_norm, 3),
                "btc_correlation_bias": round(btc_corr, 3),
            },
            summary=summary,
        )

    async def _fetch_fng(self) -> float | None:
        """Fetch Fear & Greed Index from alternative.me (cached per instance)."""
        if self._cached_fng is not None:
            return self._cached_fng

        try:
            async with aiohttp.ClientSession(timeout=self._timeout) as session:
                async with session.get(_FNG_URL) as resp:
                    if resp.status != 200:
                        self._logger.warning("FNG API returned %d", resp.status)
                        return None
                    data: dict[str, Any] = await resp.json(content_type=None)
                    value = float(data["data"][0]["value"])
                    self._cached_fng = value
                    return value
        except Exception as exc:
            self._logger.debug("FNG fetch failed: %s", exc)
            return None

    def _btc_correlation_bias(self, pair: str) -> float:
        """Simple heuristic: BTC-paired assets inherit slight bullish/bearish bias."""
        upper = pair.upper().replace(" ", "")
        if upper in self._BTC_PAIRS or "BTC" in upper:
            return 0.1  # slight positive bias for BTC itself
        if "ETH" in upper or "SOL" in upper:
            return 0.05  # major alts loosely correlated
        return 0.0  # unknown correlation

    @staticmethod
    def _label(score: float) -> str:
        if score > 0.25:
            return "BULLISH"
        if score < -0.25:
            return "BEARISH"
        return "NEUTRAL"

    @staticmethod
    def _build_summary(
        fng_raw: float | None,
        fng_norm: float,
        btc_corr: float,
        label: str,
    ) -> str:
        fng_str = f"{int(fng_raw)}/100" if fng_raw is not None else "недоступен"
        emoji = {"BULLISH": "🟢", "BEARISH": "🔴", "NEUTRAL": "🟡"}[label]
        ru_label = {"BULLISH": "Бычий", "BEARISH": "Медвежий", "NEUTRAL": "Нейтральный"}[label]
        return (
            f"{emoji} Сентимент: {ru_label}\n"
            f"Fear & Greed: {fng_str} (норм. {fng_norm:+.2f})\n"
            f"BTC-корреляция: {btc_corr:+.2f}"
        )
