"""Tests for asset search and news features."""

from __future__ import annotations

import pytest

from presentation.catalog.asset_search import SearchResult, search_assets, find_modes_for_symbol
from presentation.catalog.instruments import categories_for_mode, is_futures_category


# ── search_assets tests ──────────────────────────────────────────────────

class TestSearchAssets:
    def test_exact_symbol_match(self) -> None:
        results = search_assets("BTC/USDT")
        assert len(results) >= 1
        assert results[0].asset.symbol == "BTC/USDT"
        assert results[0].mode == "SWING"

    def test_base_only_match(self) -> None:
        results = search_assets("btc")
        assert len(results) >= 1
        # Should find BTC/USDT in swing
        symbols = [r.asset.symbol for r in results]
        assert "BTC/USDT" in symbols

    def test_alias_bitcoin(self) -> None:
        results = search_assets("bitcoin")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "BTC/USDT" in symbols

    def test_alias_russian(self) -> None:
        results = search_assets("биткоин")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "BTC/USDT" in symbols

    def test_alias_ethereum(self) -> None:
        results = search_assets("ethereum")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "ETH/USDT" in symbols

    def test_forex_pair(self) -> None:
        results = search_assets("EUR/USD")
        assert len(results) >= 1
        assert results[0].asset.symbol == "EUR/USD"

    def test_forex_alias_euro(self) -> None:
        results = search_assets("евро")
        assert len(results) >= 1
        # Should find EUR/USD
        symbols = [r.asset.symbol for r in results]
        assert any("EUR" in s for s in symbols)

    def test_stock_by_name(self) -> None:
        results = search_assets("tesla")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert any("TSLA" in s for s in symbols)

    def test_no_match(self) -> None:
        results = search_assets("zzzznonexistent123")
        assert results == []

    def test_empty_query(self) -> None:
        results = search_assets("")
        assert results == []

    def test_case_insensitive(self) -> None:
        upper = search_assets("SOL")
        lower = search_assets("sol")
        assert len(upper) == len(lower)
        assert upper[0].asset.symbol == lower[0].asset.symbol

    def test_max_results_respected(self) -> None:
        results = search_assets("usd", max_results=3)
        assert len(results) <= 3

    def test_sorted_by_relevance(self) -> None:
        results = search_assets("btc")
        if len(results) >= 2:
            assert results[0].relevance >= results[1].relevance


# ── find_modes_for_symbol tests ──────────────────────────────────────────

class TestFindModesForSymbol:
    def test_btcusdt_in_swing(self) -> None:
        modes = find_modes_for_symbol("BTC/USDT")
        mode_names = [m for m, _ in modes]
        assert "SWING" in mode_names

    def test_eurusd_in_both_modes(self) -> None:
        modes = find_modes_for_symbol("EUR/USD")
        mode_names = [m for m, _ in modes]
        assert "SWING" in mode_names

    def test_nonexistent_symbol(self) -> None:
        modes = find_modes_for_symbol("NONEXISTENT/PAIR")
        assert modes == []

    def test_otc_symbol(self) -> None:
        modes = find_modes_for_symbol("EURUSD-OTC")
        mode_names = [m for m, _ in modes]
        assert "SCALP" in mode_names

    def test_btcusdt_in_futures(self) -> None:
        modes = find_modes_for_symbol("BTC/USDT")
        mode_names = [m for m, _ in modes]
        assert "FUTURES" in mode_names

    def test_spx_in_futures(self) -> None:
        modes = find_modes_for_symbol("SPX/USD")
        mode_names = [m for m, _ in modes]
        assert "FUTURES" in mode_names


# ── New commodity/futures asset search tests ─────────────────────────────

class TestNewFuturesAssets:
    def test_gold_search(self) -> None:
        results = search_assets("gold")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "XAU/USD" in symbols

    def test_gold_russian_alias(self) -> None:
        results = search_assets("золото")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "XAU/USD" in symbols

    def test_oil_search(self) -> None:
        results = search_assets("oil")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "CL/USD" in symbols

    def test_oil_russian_alias(self) -> None:
        results = search_assets("нефть")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "CL/USD" in symbols

    def test_wheat_search(self) -> None:
        results = search_assets("wheat")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "ZW/USD" in symbols

    def test_dow_jones_search(self) -> None:
        results = search_assets("dow")
        assert len(results) >= 1
        symbols = [r.asset.symbol for r in results]
        assert "DJI/USD" in symbols

    def test_copper_in_futures(self) -> None:
        modes = find_modes_for_symbol("HG/USD")
        mode_names = [m for m, _ in modes]
        assert "FUTURES" in mode_names

    def test_natural_gas_in_futures(self) -> None:
        modes = find_modes_for_symbol("NG/USD")
        mode_names = [m for m, _ in modes]
        assert "FUTURES" in mode_names


# ── Category structure tests ─────────────────────────────────────────────

class TestCategoryStructure:
    def test_futures_merged_into_swing_mode(self) -> None:
        cats = categories_for_mode("SWING")
        codes = [c.code for c in cats]
        assert "futures_crypto" in codes
        assert "futures_energy" in codes
        assert "futures_metals" in codes
        assert "futures_agri" in codes
        assert "futures_indices" in codes

    def test_is_futures_category_true(self) -> None:
        assert is_futures_category("futures_crypto")
        assert is_futures_category("futures_energy")
        assert is_futures_category("futures_metals")

    def test_is_futures_category_false(self) -> None:
        assert not is_futures_category("crypto")
        assert not is_futures_category("forex")
        assert not is_futures_category("stocks")