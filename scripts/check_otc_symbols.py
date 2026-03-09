"""Diagnostic script — lists all OTC symbols available on the MT5 server
and checks which symbols from the bot catalog actually exist.

Usage:
    python scripts/check_otc_symbols.py
"""

from __future__ import annotations

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import MetaTrader5 as mt5
except ImportError:
    print("MetaTrader5 не установлен. pip install MetaTrader5")
    sys.exit(1)

from config import load_settings

settings = load_settings()

# ── Init MT5 ──────────────────────────────────────────────────────────
kwargs: dict = {}
if settings.mt5_path:
    kwargs["path"] = settings.mt5_path
if settings.mt5_login:
    kwargs["login"] = settings.mt5_login
if settings.mt5_password:
    kwargs["password"] = settings.mt5_password
if settings.mt5_server:
    kwargs["server"] = settings.mt5_server

if not mt5.initialize(**kwargs):
    code, msg = mt5.last_error()
    print(f"MT5 init failed: [{code}] {msg}")
    sys.exit(1)

print("MT5 connected:", mt5.account_info().server if mt5.account_info() else "unknown")
print()

# ── 1. Все OTC-символы на сервере ─────────────────────────────────────
print("=" * 60)
print("ВСЕ OTC-СИМВОЛЫ НА СЕРВЕРЕ (содержат 'otc' или 'OTC' или 'pko'):")
print("=" * 60)
all_symbols = mt5.symbols_get()
otc_symbols = []
for s in (all_symbols or []):
    name_lower = s.name.lower()
    if "otc" in name_lower or "pko" in name_lower:
        otc_symbols.append(s.name)

otc_symbols.sort()
for name in otc_symbols:
    info = mt5.symbol_info(name)
    bid = info.bid if info else 0
    ask = info.ask if info else 0
    print(f"  {name:<30} bid={bid:.5f}  ask={ask:.5f}")

print(f"\nИтого OTC-символов на сервере: {len(otc_symbols)}")
print()

# ── 2. Проверяем символы из каталога бота ──────────────────────────────
from presentation.catalog.instruments import categories_for_mode, get_category

BOT_OTC_SYMBOLS: list[str] = []
for cat in categories_for_mode("SCALP"):
    if cat.market == "otc":
        for asset in cat.assets:
            BOT_OTC_SYMBOLS.append(asset.symbol)

from infrastructure.market.mt5_provider import _normalise_symbol

print("=" * 60)
print("ПРОВЕРКА КАТАЛОГА БОТА:")
print("=" * 60)
ok_count = 0
fail_count = 0
for bot_sym in BOT_OTC_SYMBOLS:
    mt5_sym = _normalise_symbol(bot_sym)
    # Try to select and get info
    mt5.symbol_select(mt5_sym, True)
    info = mt5.symbol_info(mt5_sym)
    if info and info.bid > 0:
        status = "✅ OK"
        ok_count += 1
    elif info:
        status = "⚠️  Существует, но bid=0"
        fail_count += 1
    else:
        status = "❌ НЕ НАЙДЕН"
        fail_count += 1
    print(f"  {bot_sym:<20} → {mt5_sym:<25} {status}")

print(f"\n✅ Работают: {ok_count}  ❌ Не работают: {fail_count}")
print()

# ── 3. Предложения по маппингу ─────────────────────────────────────────
if fail_count > 0:
    print("=" * 60)
    print("ВОЗМОЖНЫЕ СОВПАДЕНИЯ ДЛЯ НЕРАБОЧИХ СИМВОЛОВ:")
    print("=" * 60)
    for bot_sym in BOT_OTC_SYMBOLS:
        mt5_sym = _normalise_symbol(bot_sym)
        info = mt5.symbol_info(mt5_sym)
        if info and info.bid > 0:
            continue
        # Try to find similar symbols
        base = bot_sym.replace("-OTC", "").replace("/", "")
        candidates = [s for s in otc_symbols if base.upper() in s.upper()]
        if candidates:
            print(f"  {bot_sym} → возможные варианты: {candidates}")
        else:
            print(f"  {bot_sym} → совпадений не найдено на сервере")

mt5.shutdown()
