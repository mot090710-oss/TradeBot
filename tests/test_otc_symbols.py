"""Test that every OTC symbol from the catalog normalizes correctly
and matches an MT5 terminal symbol.

Run interactively with MT5 terminal open:
    python -m pytest tests/test_otc_symbols.py -v

Or run the quick smoke-test (no MT5 needed):
    python -m pytest tests/test_otc_symbols.py -k "not mt5_live" -v
"""

from __future__ import annotations

import pytest

from infrastructure.market.mt5_provider import _normalise_symbol
from presentation.catalog.instruments import (
    OTC_CRYPTO_STOCKS_ASSETS,
    OTC_EXOTIC_ASSETS,
    OTC_FOREX_ASSETS,
)

# All OTC assets from the catalog
ALL_OTC_ASSETS = list(OTC_FOREX_ASSETS) + list(OTC_EXOTIC_ASSETS) + list(OTC_CRYPTO_STOCKS_ASSETS)


# --- Known MT5 symbols from broker (screenshots) ---
EXPECTED_MT5_SYMBOLS = {
    # OTC Forex
    "EURUSD-OTCpko",
    "GBPUSD-OTCpko",
    "AUDUSD-OTCpko",
    "NZDUSD-OTCpko",
    "USDCAD-OTCpko",
    "USDCHF-OTCpko",
    "USDJPY-OTCpko",
    "AUDCAD-OTCpko",
    "AUDCHF-OTCpko",
    "AUDJPY-OTCpko",
    "AUDNZD-OTCpko",
    "CADCHF-OTCpko",
    "CADJPY-OTCpko",
    "CHFJPY-OTCpko",
    "EURCHF-OTCpko",
    "EURGBP-OTCpko",
    "EURJPY-OTCpko",
    "EURNZD-OTCpko",
    "GBPAUD-OTCpko",
    "GBPJPY-OTCpko",
    "NZDJPY-OTCpko",
    # OTC Exotic
    "CHFNOK-OTCpko",
    "EURHUF-OTCpko",
    "EURRUB-OTCpko",
    "EURTRY-OTCpko",
    "USDBDT-OTCpko",
    "USDCLP-OTCpko",
    "USDCNH-OTCpko",
    "USDCOP-OTCpko",
    "USDEGP-OTCpko",
    "USDIDR-OTCpko",
    "USDINR-OTCpko",
    "USDMYR-OTCpko",
    "USDPHP-OTCpko",
    "USDPKR-OTCpko",
    "USDRUB-OTCpko",
    "USDTHB-OTCpko",
    "USDVND-OTCpko",
    # OTC Crypto & Stocks
    "BTCUSDpko",  # special case — no "-OTC" suffix in MT5
    "BTCETF-OTCpko",
    "DOGEUS-OTCpko",
    "CHAINL-OTCpko",
    "CARDAN-OTCpko",
    "AAPSTK-OTCpko",
    "ALISTK-OTCpko",
    "AXPSTK-OTCpko",
    "BOISTK-OTCpko",
    "CITSTK-OTCpko",
    "FABSTK-OTCpko",
    "INTSTK-OTCpko",
    "MCDSTK-OTCpko",
    "MSFSTK-OTCpko",
    "NFLSTK-OTCpko",
    "PFESTK-OTCpko",
    "TSLSTK-OTCpko",
    "TWISTK-OTCpko",
    "VISSTK-OTCpko",
}


class TestOTCNormalization:
    """Verify every catalog OTC symbol normalizes to a valid MT5 name."""

    @pytest.mark.parametrize(
        "asset", ALL_OTC_ASSETS, ids=[a.symbol for a in ALL_OTC_ASSETS]
    )
    def test_normalise_symbol_produces_known_mt5_name(self, asset):
        mt5_name = _normalise_symbol(asset.symbol)
        assert mt5_name in EXPECTED_MT5_SYMBOLS, (
            f"{asset.symbol} -> {mt5_name} not in expected MT5 symbols"
        )

    def test_all_expected_symbols_are_covered(self):
        """Every known MT5 symbol is reachable from the catalog."""
        produced = {_normalise_symbol(a.symbol) for a in ALL_OTC_ASSETS}
        missing = EXPECTED_MT5_SYMBOLS - produced
        assert not missing, f"MT5 symbols not in catalog: {missing}"

    def test_catalog_count(self):
        assert len(ALL_OTC_ASSETS) == 57

    def test_no_duplicates(self):
        symbols = [a.symbol for a in ALL_OTC_ASSETS]
        assert len(symbols) == len(set(symbols)), "Duplicate symbols in catalog"

    def test_btcusd_special_case(self):
        assert _normalise_symbol("BTCUSD-OTC") == "BTCUSDpko"

    def test_regular_otc(self):
        assert _normalise_symbol("EURUSD-OTC") == "EURUSD-OTCpko"
        assert _normalise_symbol("USDBDT-OTC") == "USDBDT-OTCpko"
        assert _normalise_symbol("AUDCAD-OTC") == "AUDCAD-OTCpko"
        assert _normalise_symbol("TSLSTK-OTC") == "TSLSTK-OTCpko"
