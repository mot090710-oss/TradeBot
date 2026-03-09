"""Use case: search for an asset and build an info card."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from domain.interfaces.market_provider import MarketDataProvider
from domain.interfaces.news_provider import NewsItem, NewsProvider
from domain.interfaces.sentiment import SentimentAnalyzer, SentimentResult
from presentation.catalog.asset_search import SearchResult, find_modes_for_symbol, search_assets


@dataclass(frozen=True, slots=True)
class AssetCard:
    """Rich info card about an asset."""

    symbol: str
    title: str
    price: Decimal | None
    change_24h_pct: float | None
    modes: list[tuple[str, str]]  # [(mode, category_title), ...]
    sentiment: SentimentResult | None
    news: list[NewsItem]
    search_results: list[SearchResult]


class SearchAssetUseCase:
    """Resolves user query to asset info card with price, news, sentiment."""

    def __init__(
        self,
        market_provider: MarketDataProvider,
        news_provider: NewsProvider | None,
        sentiment_analyzer: SentimentAnalyzer | None,
        logger: logging.Logger,
    ) -> None:
        self._market = market_provider
        self._news = news_provider
        self._sentiment = sentiment_analyzer
        self._logger = logger

    async def execute(self, raw_query: str) -> AssetCard | None:
        """Search for asset and gather info.

        Returns ``None`` if nothing matches the query.
        """
        results = search_assets(raw_query, max_results=6)
        if not results:
            return None

        best = results[0]
        symbol = best.asset.symbol
        title = best.asset.title

        # Find all modes this symbol appears in
        mode_tuples = find_modes_for_symbol(symbol)
        modes = [(m, cat.title) for m, cat in mode_tuples]
        if not modes:
            modes = [(best.mode, best.category.title)]

        # Fetch price, sentiment, and news concurrently
        import asyncio

        price_task = self._fetch_price(symbol)
        news_task = self._fetch_news(symbol)
        sentiment_task = self._fetch_sentiment(symbol)

        price_result, news_result, sentiment_result = await asyncio.gather(
            price_task, news_task, sentiment_task, return_exceptions=True,
        )

        price: Decimal | None = None
        change_pct: float | None = None
        if isinstance(price_result, tuple):
            price, change_pct = price_result

        news: list[NewsItem] = []
        if isinstance(news_result, list):
            news = news_result

        sentiment: SentimentResult | None = None
        if isinstance(sentiment_result, SentimentResult):
            sentiment = sentiment_result

        return AssetCard(
            symbol=symbol,
            title=title,
            price=price,
            change_24h_pct=change_pct,
            modes=modes,
            sentiment=sentiment,
            news=news,
            search_results=results,
        )

    async def _fetch_price(self, symbol: str) -> tuple[Decimal, float | None] | None:
        """Fetch last close price from OHLCV data."""
        try:
            df = await self._market.get_ohlcv(pair=symbol, timeframe="1h", limit=25)
            if df is None or df.empty:
                return None
            close_now = Decimal(str(df["close"].iloc[-1]))
            # Calculate 24h change (approximate: last 24 candles for 1h TF)
            change_pct: float | None = None
            if len(df) >= 24:
                close_24h_ago = float(df["close"].iloc[-24])
                close_current = float(df["close"].iloc[-1])
                if close_24h_ago > 0:
                    change_pct = ((close_current - close_24h_ago) / close_24h_ago) * 100
            return close_now, change_pct
        except Exception as exc:
            self._logger.debug("Price fetch failed for %s: %s", symbol, exc)
            return None

    async def _fetch_news(self, symbol: str) -> list[NewsItem]:
        """Fetch news if provider is available."""
        if self._news is None:
            return []
        try:
            return await self._news.fetch_news(symbol, limit=5)
        except Exception as exc:
            self._logger.debug("News fetch failed for %s: %s", symbol, exc)
            return []

    async def _fetch_sentiment(self, symbol: str) -> SentimentResult | None:
        """Fetch sentiment if analyzer is available."""
        if self._sentiment is None:
            return None
        try:
            return await self._sentiment.analyze(symbol)
        except Exception as exc:
            self._logger.debug("Sentiment fetch failed for %s: %s", symbol, exc)
            return None
