"""Asset search index — fuzzy lookup across all instrument catalogs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from presentation.catalog.instruments import (
    SWING_CATEGORIES,
    SCALP_CATEGORIES,
    FUTURES_CATEGORIES,
    AssetItem,
    InstrumentCategory,
    is_futures_category,
)


@dataclass(frozen=True, slots=True)
class SearchResult:
    """Single matched asset with location metadata."""

    asset: AssetItem
    category: InstrumentCategory
    mode: str  # "SWING" or "SCALP"
    relevance: int  # higher = better match


# ── Alias map: common names → canonical base symbol ──────────────────────
_ALIASES: Final[dict[str, str]] = {
    # Crypto
    "bitcoin": "BTC", "биткоин": "BTC", "биток": "BTC", "btc": "BTC",
    "ethereum": "ETH", "эфир": "ETH", "эфириум": "ETH", "eth": "ETH",
    "solana": "SOL", "солана": "SOL", "sol": "SOL",
    "ripple": "XRP", "рипл": "XRP", "xrp": "XRP",
    "dogecoin": "DOGE", "дож": "DOGE", "doge": "DOGE",
    "cardano": "ADA", "кардано": "ADA", "ada": "ADA",
    "toncoin": "TON", "тон": "TON", "ton": "TON",
    "litecoin": "LTC", "лайткоин": "LTC", "ltc": "LTC",
    "avalanche": "AVAX", "avax": "AVAX",
    "chainlink": "LINK", "линк": "LINK", "link": "LINK",
    "arbitrum": "ARB", "arb": "ARB",
    "optimism": "OP", "op": "OP",
    "polygon": "MATIC", "полигон": "MATIC", "matic": "MATIC",
    "near": "NEAR",
    "aptos": "APT", "apt": "APT",
    "cosmos": "ATOM", "atom": "ATOM",
    "tron": "TRX", "trx": "TRX",
    "uniswap": "UNI", "uni": "UNI",
    "sui": "SUI",
    "injective": "INJ", "inj": "INJ",
    "filecoin": "FIL", "fil": "FIL",
    "bitcoincash": "BCH", "bch": "BCH",
    # Forex
    "euro": "EUR", "евро": "EUR", "eur": "EUR", "eurusd": "EUR",
    "pound": "GBP", "фунт": "GBP", "gbp": "GBP", "gbpusd": "GBP",
    "yen": "JPY", "йена": "JPY", "jpy": "JPY", "usdjpy": "JPY",
    "aussie": "AUD", "aud": "AUD", "audusd": "AUD",
    "franc": "CHF", "франк": "CHF", "chf": "CHF", "usdchf": "CHF",
    "loonie": "CAD", "cad": "CAD", "usdcad": "CAD",
    # Commodities
    "gold": "XAU", "золото": "XAU", "xau": "XAU", "xauusd": "XAU",
    "silver": "XAG", "серебро": "XAG", "xag": "XAG",
    "oil": "CL", "нефть": "CL", "crudeoil": "CL", "wti": "CL", "cl": "CL",
    "brent": "BRENT", "брент": "BRENT",
    "naturalgas": "NG", "газ": "NG", "ng": "NG",
    "copper": "HG", "медь": "HG", "hg": "HG",
    "corn": "ZC", "кукуруза": "ZC", "zc": "ZC",
    "soybeans": "ZS", "соя": "ZS", "zs": "ZS",
    "wheat": "ZW", "пшеница": "ZW", "zw": "ZW",
    "dowjones": "DJI", "dow": "DJI", "dji": "DJI", "доуджонс": "DJI",
    # Stocks
    "apple": "AAPL", "aapl": "AAPL", "эпл": "AAPL",
    "microsoft": "MSFT", "msft": "MSFT", "майкрософт": "MSFT",
    "nvidia": "NVDA", "nvda": "NVDA", "нвидиа": "NVDA",
    "tesla": "TSLA", "tsla": "TSLA", "тесла": "TSLA",
    "amazon": "AMZN", "amzn": "AMZN", "амазон": "AMZN",
    # Indices
    "s&p": "SPX", "s&p500": "SPX", "spx": "SPX", "сп500": "SPX",
    "nasdaq": "NDX", "ndx": "NDX", "насдак": "NDX",
    "dxy": "DXY", "доллар индекс": "DXY",
    "vix": "VIX", "викс": "VIX",
    "dax": "DAX", "дакс": "DAX",
}


def _normalize_query(raw: str) -> str:
    """Lowercase, strip whitespace, remove common decorations."""
    return raw.strip().lower().replace(" ", "").replace("-", "").replace("_", "")


def _score_match(query_norm: str, canonical_base: str, asset: AssetItem) -> int:
    """Score how well a query matches an asset (0 = no match)."""
    symbol_upper = asset.symbol.upper()
    title_lower = asset.title.lower()
    query_upper = query_norm.upper()

    # Exact symbol match (best)
    if query_upper == symbol_upper or query_upper == symbol_upper.replace("/", ""):
        return 100

    # Symbol starts with query or query starts with base
    base_from_symbol = symbol_upper.split("/")[0].replace("-OTC", "")
    if query_upper == base_from_symbol:
        return 90

    if canonical_base == base_from_symbol:
        return 85

    # Partial match: query appears in symbol
    if query_upper in symbol_upper.replace("/", ""):
        return 70

    # Title match
    if query_norm in title_lower.replace(" ", ""):
        return 60

    # Base in symbol
    if canonical_base in base_from_symbol:
        return 50

    return 0


def search_assets(raw_query: str, *, max_results: int = 8) -> list[SearchResult]:
    """Search all catalogs for assets matching the query.

    Returns results sorted by relevance (highest first), deduplicating
    assets that appear in multiple modes (SWING preferred over SCALP).
    """
    query_norm = _normalize_query(raw_query)
    if not query_norm:
        return []

    # Resolve alias → canonical base
    canonical = _ALIASES.get(query_norm, query_norm.upper())

    results: list[SearchResult] = []
    seen_symbols: set[str] = set()

    # Search SWING first (higher priority)
    for cat in SWING_CATEGORIES:
        for asset in cat.assets:
            score = _score_match(query_norm, canonical, asset)
            if score > 0 and asset.symbol not in seen_symbols:
                seen_symbols.add(asset.symbol)
                results.append(SearchResult(
                    asset=asset,
                    category=cat,
                    mode="SWING",
                    relevance=score,
                ))

    # Then FUTURES
    for cat in FUTURES_CATEGORIES:
        for asset in cat.assets:
            score = _score_match(query_norm, canonical, asset)
            if score > 0 and asset.symbol not in seen_symbols:
                seen_symbols.add(asset.symbol)
                results.append(SearchResult(
                    asset=asset,
                    category=cat,
                    mode="FUTURES",
                    relevance=score,
                ))

    # Then SCALP
    for cat in SCALP_CATEGORIES:
        for asset in cat.assets:
            score = _score_match(query_norm, canonical, asset)
            if score > 0 and asset.symbol not in seen_symbols:
                seen_symbols.add(asset.symbol)
                results.append(SearchResult(
                    asset=asset,
                    category=cat,
                    mode="SCALP",
                    relevance=score,
                ))

    results.sort(key=lambda r: r.relevance, reverse=True)
    return results[:max_results]


def find_modes_for_symbol(symbol: str) -> list[tuple[str, InstrumentCategory]]:
    """Find all (mode, category) pairs where a symbol appears."""
    result: list[tuple[str, InstrumentCategory]] = []
    for cat in SWING_CATEGORIES:
        for asset in cat.assets:
            if asset.symbol == symbol:
                result.append(("SWING", cat))
                break
    for cat in FUTURES_CATEGORIES:
        for asset in cat.assets:
            if asset.symbol == symbol:
                result.append(("FUTURES", cat))
                break
    for cat in SCALP_CATEGORIES:
        for asset in cat.assets:
            if asset.symbol == symbol:
                result.append(("SCALP", cat))
                break
    return result
