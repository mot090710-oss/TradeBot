"""Instrument classes and assets shown in Telegram menus."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final


@dataclass(frozen=True, slots=True)
class AssetItem:
    """Single asset choice in UI."""

    title: str
    symbol: str


@dataclass(frozen=True, slots=True)
class InstrumentCategory:
    """Grouped instruments shown before asset selection."""

    code: str
    title: str
    assets: tuple[AssetItem, ...]
    market: str = "crypto"


def _a(title: str, symbol: str) -> AssetItem:
    return AssetItem(title=title, symbol=symbol)


CRYPTO_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("BTC/USDT", "BTC/USDT"),
    _a("ETH/USDT", "ETH/USDT"),
    _a("SOL/USDT", "SOL/USDT"),
    _a("XRP/USDT", "XRP/USDT"),
    _a("DOGE/USDT", "DOGE/USDT"),
    _a("ADA/USDT", "ADA/USDT"),
    _a("TON/USDT", "TON/USDT"),
    _a("LTC/USDT", "LTC/USDT"),
    _a("AVAX/USDT", "AVAX/USDT"),
    _a("LINK/USDT", "LINK/USDT"),
    _a("ARB/USDT", "ARB/USDT"),
    _a("OP/USDT", "OP/USDT"),
    _a("MATIC/USDT", "MATIC/USDT"),
    _a("NEAR/USDT", "NEAR/USDT"),
    _a("APT/USDT", "APT/USDT"),
    _a("ATOM/USDT", "ATOM/USDT"),
    _a("TRX/USDT", "TRX/USDT"),
    _a("BCH/USDT", "BCH/USDT"),
    _a("FIL/USDT", "FIL/USDT"),
    _a("UNI/USDT", "UNI/USDT"),
    _a("SUI/USDT", "SUI/USDT"),
    _a("INJ/USDT", "INJ/USDT"),
)

FOREX_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("EUR/USD", "EUR/USD"),
    _a("GBP/USD", "GBP/USD"),
    _a("USD/JPY", "USD/JPY"),
    _a("AUD/USD", "AUD/USD"),
    _a("USD/CHF", "USD/CHF"),
    _a("USD/CAD", "USD/CAD"),
)

# --------------- OTC assets (Pocket Option via MT5) ---------------

OTC_FOREX_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("EURUSD-OTC", "EURUSD-OTC"),
    _a("GBPUSD-OTC", "GBPUSD-OTC"),
    _a("AUDUSD-OTC", "AUDUSD-OTC"),
    _a("NZDUSD-OTC", "NZDUSD-OTC"),
    _a("USDCAD-OTC", "USDCAD-OTC"),
    _a("USDCHF-OTC", "USDCHF-OTC"),
    _a("USDJPY-OTC", "USDJPY-OTC"),
    _a("AUDCAD-OTC", "AUDCAD-OTC"),
    _a("AUDCHF-OTC", "AUDCHF-OTC"),
    _a("AUDJPY-OTC", "AUDJPY-OTC"),
    _a("AUDNZD-OTC", "AUDNZD-OTC"),
    _a("CADCHF-OTC", "CADCHF-OTC"),
    _a("CADJPY-OTC", "CADJPY-OTC"),
    _a("CHFJPY-OTC", "CHFJPY-OTC"),
    _a("EURCHF-OTC", "EURCHF-OTC"),
    _a("EURGBP-OTC", "EURGBP-OTC"),
    _a("EURJPY-OTC", "EURJPY-OTC"),
    _a("EURNZD-OTC", "EURNZD-OTC"),
    _a("GBPAUD-OTC", "GBPAUD-OTC"),
    _a("GBPJPY-OTC", "GBPJPY-OTC"),
    _a("NZDJPY-OTC", "NZDJPY-OTC"),
)

OTC_EXOTIC_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("CHFNOK-OTC", "CHFNOK-OTC"),
    _a("EURHUF-OTC", "EURHUF-OTC"),
    _a("EURRUB-OTC", "EURRUB-OTC"),
    _a("EURTRY-OTC", "EURTRY-OTC"),
    _a("USDBDT-OTC", "USDBDT-OTC"),
    _a("USDCLP-OTC", "USDCLP-OTC"),
    _a("USDCNH-OTC", "USDCNH-OTC"),
    _a("USDCOP-OTC", "USDCOP-OTC"),
    _a("USDEGP-OTC", "USDEGP-OTC"),
    _a("USDIDR-OTC", "USDIDR-OTC"),
    _a("USDINR-OTC", "USDINR-OTC"),
    _a("USDMYR-OTC", "USDMYR-OTC"),
    _a("USDPHP-OTC", "USDPHP-OTC"),
    _a("USDPKR-OTC", "USDPKR-OTC"),
    _a("USDRUB-OTC", "USDRUB-OTC"),
    _a("USDTHB-OTC", "USDTHB-OTC"),
    _a("USDVND-OTC", "USDVND-OTC"),
)

OTC_CRYPTO_STOCKS_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("BTCUSD-OTC", "BTCUSD-OTC"),
    _a("BTCETF-OTC", "BTCETF-OTC"),
    _a("DOGEUS-OTC", "DOGEUS-OTC"),
    _a("CHAINL-OTC", "CHAINL-OTC"),
    _a("CARDAN-OTC", "CARDAN-OTC"),
    _a("AAPSTK-OTC", "AAPSTK-OTC"),
    _a("ALISTK-OTC", "ALISTK-OTC"),
    _a("AXPSTK-OTC", "AXPSTK-OTC"),
    _a("BOISTK-OTC", "BOISTK-OTC"),
    _a("CITSTK-OTC", "CITSTK-OTC"),
    _a("FABSTK-OTC", "FABSTK-OTC"),
    _a("INTSTK-OTC", "INTSTK-OTC"),
    _a("MCDSTK-OTC", "MCDSTK-OTC"),
    _a("MSFSTK-OTC", "MSFSTK-OTC"),
    _a("NFLSTK-OTC", "NFLSTK-OTC"),
    _a("PFESTK-OTC", "PFESTK-OTC"),
    _a("TSLSTK-OTC", "TSLSTK-OTC"),
    _a("TWISTK-OTC", "TWISTK-OTC"),
    _a("VISSTK-OTC", "VISSTK-OTC"),
)


FUTURES_CRYPTO_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("BTC/USDT", "BTC/USDT"),
    _a("ETH/USDT", "ETH/USDT"),
    _a("SOL/USDT", "SOL/USDT"),
    _a("XRP/USDT", "XRP/USDT"),
    _a("DOGE/USDT", "DOGE/USDT"),
    _a("ADA/USDT", "ADA/USDT"),
    _a("AVAX/USDT", "AVAX/USDT"),
    _a("LINK/USDT", "LINK/USDT"),
    _a("LTC/USDT", "LTC/USDT"),
    _a("TON/USDT", "TON/USDT"),
)

FUTURES_ENERGY_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("Crude Oil (WTI)", "CL/USD"),
    _a("Brent Oil", "BRENT/USD"),
    _a("Natural Gas", "NG/USD"),
)

FUTURES_METALS_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("Gold", "XAU/USD"),
    _a("Silver", "XAG/USD"),
    _a("Copper", "HG/USD"),
)

FUTURES_AGRI_ASSETS: Final[tuple[AssetItem, ...]] = (
    _a("Corn", "ZC/USD"),
    _a("Soybeans", "ZS/USD"),
    _a("Wheat", "ZW/USD"),
)


SWING_CATEGORIES: Final[tuple[InstrumentCategory, ...]] = (
    InstrumentCategory(
        code="crypto",
        title="Криптовалюты",
        assets=CRYPTO_ASSETS,
        market="crypto",
    ),
    InstrumentCategory(
        code="forex",
        title="Форекс",
        assets=FOREX_ASSETS,
        market="forex",
    ),
    InstrumentCategory(
        code="stocks",
        title="Акции",
        assets=(
            _a("AAPL", "AAPL/USD"),
            _a("MSFT", "MSFT/USD"),
            _a("NVDA", "NVDA/USD"),
            _a("TSLA", "TSLA/USD"),
            _a("AMZN", "AMZN/USD"),
        ),
        market="stocks",
    ),
    InstrumentCategory(
        code="bonds",
        title="Облигации",
        assets=(
            _a("UST 2Y", "UST2Y/USD"),
            _a("UST 10Y", "UST10Y/USD"),
            _a("UST 30Y", "UST30Y/USD"),
            _a("EU 10Y", "EU10Y/USD"),
        ),
        market="bonds",
    ),
    InstrumentCategory(
        code="indices",
        title="Индексы",
        assets=(
            _a("S&P 500", "SPX/USD"),
            _a("NASDAQ 100", "NDX/USD"),
            _a("DXY", "DXY/USD"),
            _a("VIX", "VIX/USD"),
            _a("DAX", "DAX/USD"),
        ),
        market="indices",
    ),
)


SCALP_CATEGORIES: Final[tuple[InstrumentCategory, ...]] = (
    InstrumentCategory(
        code="otc_forex",
        title="OTC Форекс",
        assets=OTC_FOREX_ASSETS,
        market="otc",
    ),
    InstrumentCategory(
        code="otc_exotic",
        title="OTC Экзотика",
        assets=OTC_EXOTIC_ASSETS,
        market="otc",
    ),
    InstrumentCategory(
        code="otc_crypto_stocks",
        title="OTC Крипто & Акции",
        assets=OTC_CRYPTO_STOCKS_ASSETS,
        market="otc",
    ),
    InstrumentCategory(
        code="forex_pairs",
        title="Forex (Рынок)",
        assets=FOREX_ASSETS,
        market="forex",
    ),
)


FUTURES_CATEGORIES: Final[tuple[InstrumentCategory, ...]] = (
    InstrumentCategory(
        code="futures_crypto",
        title="🔥 Крипто фьючерсы",
        assets=FUTURES_CRYPTO_ASSETS,
        market="crypto",
    ),
    InstrumentCategory(
        code="futures_energy",
        title="⛽ Энергоресурсы",
        assets=FUTURES_ENERGY_ASSETS,
        market="commodity",
    ),
    InstrumentCategory(
        code="futures_metals",
        title="🥇 Металлы",
        assets=FUTURES_METALS_ASSETS,
        market="commodity",
    ),
    InstrumentCategory(
        code="futures_agri",
        title="🌾 Сельхозтовары",
        assets=FUTURES_AGRI_ASSETS,
        market="commodity",
    ),
    InstrumentCategory(
        code="futures_indices",
        title="📊 Индексы (фьючерсы)",
        assets=(
            _a("S&P 500", "SPX/USD"),
            _a("NASDAQ 100", "NDX/USD"),
            _a("Dow Jones", "DJI/USD"),
            _a("DAX", "DAX/USD"),
        ),
        market="indices",
    ),
)

# Category codes that use PositionStrategy instead of SwingStrategy
_FUTURES_CATEGORY_CODES: Final[frozenset[str]] = frozenset(
    cat.code for cat in FUTURES_CATEGORIES
)


def is_futures_category(code: str) -> bool:
    """Return True if category_code belongs to a futures (position) category."""
    return code in _FUTURES_CATEGORY_CODES


def categories_for_mode(mode: str) -> tuple[InstrumentCategory, ...]:
    """Return categories by signal mode.

    SWING mode returns both swing and futures categories (merged into Долгосрок).
    OTC categories with zero available assets are hidden.
    """
    if mode == "SWING":
        cats = SWING_CATEGORIES + FUTURES_CATEGORIES
    elif mode == "SCALP":
        cats = SCALP_CATEGORIES
    else:
        cats = SWING_CATEGORIES
    if not _otc_filter_active:
        return cats
    result: list[InstrumentCategory] = []
    for cat in cats:
        if cat.market != "otc":
            result.append(cat)
            continue
        filtered = _filter_otc_assets(cat.assets)
        if filtered:
            result.append(
                InstrumentCategory(
                    code=cat.code, title=cat.title,
                    assets=filtered, market=cat.market,
                )
            )
    return tuple(result)


def get_category(mode: str, category_code: str) -> InstrumentCategory | None:
    """Find category by mode and code.

    For OTC categories the asset list is filtered to only include
    symbols that were confirmed available during startup.
    """

    for category in categories_for_mode(mode):
        if category.code == category_code:
            if category.market == "otc":
                filtered = _filter_otc_assets(category.assets)
                if not filtered:
                    return None
                if filtered is not category.assets:
                    return InstrumentCategory(
                        code=category.code,
                        title=category.title,
                        assets=filtered,
                        market=category.market,
                    )
            return category
    return None


def get_asset(mode: str, category_code: str, index: int) -> AssetItem | None:
    """Find asset by category and index."""

    category = get_category(mode, category_code)
    if category is None or index < 0 or index >= len(category.assets):
        return None
    return category.assets[index]


def category_market(mode: str, category_code: str) -> str | None:
    """Return market name for category code."""

    category = get_category(mode, category_code)
    return category.market if category is not None else None


def is_weekend_utc(now: datetime | None = None) -> bool:
    """Return True on Saturday/Sunday in UTC."""

    current = now or datetime.now(tz=timezone.utc)
    return current.weekday() >= 5


# ── OTC availability filter ──────────────────────────────────────────────
# Populated at startup after MT5 probes which symbols have data.
# If empty — all symbols are shown (no filtering).
_available_otc: set[str] = set()
_otc_filter_active: bool = False


def set_available_otc(symbols: set[str]) -> None:
    """Activate the OTC filter with the given set of live symbols."""
    global _available_otc, _otc_filter_active
    _available_otc = symbols
    _otc_filter_active = True


def _filter_otc_assets(
    assets: tuple[AssetItem, ...],
) -> tuple[AssetItem, ...]:
    """Return only assets that passed the OTC availability probe."""
    if not _otc_filter_active:
        return assets
    return tuple(a for a in assets if a.symbol in _available_otc)
