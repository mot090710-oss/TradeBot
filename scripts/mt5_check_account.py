"""Check what account the running MT5 terminal is using."""
import sys
try:
    import MetaTrader5 as mt5
except ImportError:
    print("MetaTrader5 not installed")
    sys.exit(1)

# Try ONLY with path, nothing else - just attach to running terminal
print("Trying to attach to running terminal...")
# First shutdown any previous connection
mt5.shutdown()

import time
time.sleep(2)

# Try init with just path
ok = mt5.initialize(path=r"C:\Program Files\MetaTrader 5\terminal64.exe")
print(f"Init result: {ok}")
print(f"Last error: {mt5.last_error()}")

if ok:
    acc = mt5.account_info()
    if acc:
        print(f"Account: login={acc.login} server={acc.server} name={acc.name}")
        print(f"Balance: {acc.balance} Leverage: {acc.leverage}")
    ti = mt5.terminal_info()
    if ti:
        print(f"Terminal connected: {ti.connected}")
        print(f"Terminal community_account: {ti.community_account}")
    mt5.shutdown()
else:
    print()
    print("Terminal cannot authorize. Possible causes:")
    print("  1. MT5 terminal is not logged into ANY account")
    print("  2. The saved account credentials in the terminal expired")
    print("  3. The broker server is unreachable")
    print()
    print("FIX: Open MT5 terminal -> File -> Login to Trade Account")
    print("     Enter your PoTrade-MT5 credentials and click OK")
    print("     Make sure it shows 'Connected' in the bottom status bar")
    print("     Then restart the bot")

    # Let's also try without any path at all
    print()
    print("Trying completely bare init...")
    mt5.shutdown()
    time.sleep(1)
    ok2 = mt5.initialize()
    print(f"Bare init result: {ok2}, error: {mt5.last_error()}")
    if ok2:
        acc = mt5.account_info()
        print(f"Account: {acc.login} @ {acc.server}" if acc else "No account info")
        mt5.shutdown()
