"""RSS-based news provider using feedparser."""

from __future__ import annotations

import asyncio
import logging
import re
from functools import partial
from typing import Final

import aiohttp
import feedparser  # type: ignore[import-untyped]

from domain.interfaces.news_provider import NewsItem, NewsProvider

# ── RSS feed sources ──────────────────────────────────────────────────────
# Each tuple: (name, url, focus keywords — empty means "general finance")

_CRYPTO_FEEDS: Final[list[tuple[str, str]]] = [
    ("CoinTelegraph", "https://cointelegraph.com/rss"),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("CryptoNews", "https://cryptonews.com/news/feed/"),
]

_FINANCE_FEEDS: Final[list[tuple[str, str]]] = [
    ("Investing.com", "https://www.investing.com/rss/news.rss"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex"),
]

# Common headers to avoid being blocked by feed servers
_HEADERS: Final[dict[str, str]] = {
    "User-Agent": "Mozilla/5.0 (compatible; TradeOracleBot/1.0; +https://t.me/trade_oracle_bot)",
    "Accept": "application/rss+xml, application/xml, text/xml, */*",
}

# ── Keyword aliases so we can match "BTC/USDT" → "bitcoin" in headlines ──
_KEYWORD_MAP: Final[dict[str, list[str]]] = {
    "BTC": ["bitcoin", "btc"],
    "ETH": ["ethereum", "eth", "ether"],
    "SOL": ["solana", "sol"],
    "XRP": ["ripple", "xrp"],
    "DOGE": ["dogecoin", "doge"],
    "ADA": ["cardano", "ada"],
    "TON": ["toncoin", "ton"],
    "LTC": ["litecoin", "ltc"],
    "AVAX": ["avalanche", "avax"],
    "LINK": ["chainlink", "link"],
    "ARB": ["arbitrum", "arb"],
    "OP": ["optimism"],
    "MATIC": ["polygon", "matic"],
    "NEAR": ["near protocol", "near"],
    "APT": ["aptos", "apt"],
    "ATOM": ["cosmos", "atom"],
    "UNI": ["uniswap", "uni"],
    "SUI": ["sui"],
    "INJ": ["injective", "inj"],
    "EUR": ["euro", "eur/usd", "eurusd"],
    "GBP": ["pound", "sterling", "gbp/usd", "gbpusd"],
    "JPY": ["yen", "usd/jpy", "usdjpy"],
    "AUD": ["aussie", "aud/usd", "audusd"],
    "CHF": ["franc", "usd/chf", "usdchf"],
    "CAD": ["loonie", "usd/cad", "usdcad"],
    "XAU": ["gold", "xau"],
    "XAG": ["silver", "xag"],
    "CL": ["crude oil", "wti", "oil price"],
    "BRENT": ["brent", "brent oil"],
    "NG": ["natural gas", "natgas"],
    "HG": ["copper"],
    "ZC": ["corn"],
    "ZS": ["soybeans", "soybean"],
    "ZW": ["wheat"],
    "DJI": ["dow jones", "dow", "djia"],
    "SPX": ["s&p 500", "s&p500", "spx"],
    "NDX": ["nasdaq", "ndx"],
    "DXY": ["dollar index", "dxy"],
    "AAPL": ["apple", "aapl"],
    "MSFT": ["microsoft", "msft"],
    "NVDA": ["nvidia", "nvda"],
    "TSLA": ["tesla", "tsla"],
    "AMZN": ["amazon", "amzn"],
}


def _extract_base(query: str) -> str:
    """Extract base currency from pair notation (BTC/USDT → BTC)."""
    clean = query.upper().replace("-OTC", "").replace("/USD", "").replace("/USDT", "")
    clean = clean.replace("USDT", "").replace("USD", "").strip("/")
    return clean or query.upper()


def _build_keywords(query: str) -> list[str]:
    """Build a list of keywords to match against news headlines."""
    base = _extract_base(query)
    keywords = [base.lower(), query.lower()]
    for key, aliases in _KEYWORD_MAP.items():
        if key == base or base in key:
            keywords.extend(aliases)
    # Deduplicate while preserving order
    seen: set[str] = set()
    result: list[str] = []
    for kw in keywords:
        low = kw.lower()
        if low not in seen:
            seen.add(low)
            result.append(low)
    return result


def _is_crypto(query: str) -> bool:
    """Heuristic: contains USDT or is a known crypto base."""
    upper = query.upper().replace("-OTC", "")
    crypto_bases = {
        "BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "TON", "LTC",
        "AVAX", "LINK", "ARB", "OP", "MATIC", "NEAR", "APT", "ATOM",
        "TRX", "BCH", "FIL", "UNI", "SUI", "INJ",
    }
    base = _extract_base(upper)
    return "USDT" in upper or base in crypto_bases


def _matches(title: str, keywords: list[str]) -> bool:
    """Return True if at least one keyword appears in the title."""
    lower = title.lower()
    return any(kw in lower for kw in keywords)


class RssNewsProvider(NewsProvider):
    """Aggregates RSS feeds and filters by asset keywords."""

    def __init__(
        self,
        logger: logging.Logger,
        *,
        http_timeout: float = 8.0,
    ) -> None:
        self._logger = logger
        self._timeout = aiohttp.ClientTimeout(total=http_timeout)

    async def fetch_news(self, query: str, *, limit: int = 5) -> list[NewsItem]:
        """Fetch news from multiple RSS sources, filter by relevance."""
        keywords = _build_keywords(query)
        crypto = _is_crypto(query)

        feeds = list(_CRYPTO_FEEDS) if crypto else list(_FINANCE_FEEDS)
        # Always include both categories for broader coverage
        feeds += _FINANCE_FEEDS if crypto else _CRYPTO_FEEDS

        # Deduplicate feeds by URL
        seen_urls: set[str] = set()
        unique_feeds: list[tuple[str, str]] = []
        for name, url in feeds:
            if url not in seen_urls:
                seen_urls.add(url)
                unique_feeds.append((name, url))

        tasks = [self._fetch_feed(name, url) for name, url in unique_feeds]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_items: list[NewsItem] = []
        for result in results:
            if isinstance(result, list):
                all_items.extend(result)

        self._logger.debug(
            "RSS total items fetched: %d, keywords: %s", len(all_items), keywords[:5]
        )

        # Filter by keywords, prioritize matches
        matched = [item for item in all_items if _matches(item.title, keywords)]
        # If not enough keyword matches, add general news as fallback
        if len(matched) < limit:
            general = [item for item in all_items if item not in matched]
            matched.extend(general[: limit - len(matched)])

        return matched[:limit]

    async def _fetch_feed(self, source_name: str, url: str) -> list[NewsItem]:
        """Download and parse a single RSS feed."""
        try:
            async with aiohttp.ClientSession(timeout=self._timeout, headers=_HEADERS) as session:
                async with session.get(url, ssl=False) as resp:
                    if resp.status != 200:
                        self._logger.debug("RSS %s returned %d", source_name, resp.status)
                        return []
                    body = await resp.text()
        except Exception as exc:
            self._logger.debug("RSS %s fetch error: %s", source_name, exc)
            return []

        if not body or len(body) < 100:
            self._logger.debug("RSS %s returned empty body", source_name)
            return []

        # feedparser is sync — run in thread pool
        loop = asyncio.get_running_loop()
        parsed = await loop.run_in_executor(None, partial(feedparser.parse, body))

        items: list[NewsItem] = []
        for entry in parsed.entries[:20]:  # cap per feed
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            published = entry.get("published", "")
            if title and link:
                items.append(NewsItem(
                    title=title,
                    url=link,
                    source=source_name,
                    published=published,
                ))
        self._logger.debug("RSS %s: parsed %d items", source_name, len(items))
        return items
