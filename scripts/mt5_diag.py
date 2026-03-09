"""MT5 connection diagnostic."""
import glob
import os
import sys

try:
    import MetaTrader5 as mt5
except ImportError:
    print("MetaTrader5 not installed")
    sys.exit(1)

print("=== MT5 Diagnostic ===\n")

# 1. Bare init
print("1. Bare init (no params):")
ok = mt5.initialize()
if ok:
    info = mt5.account_info()
    print(f"   OK! Server: {info.server}, Login: {info.login}, Name: {info.name}")
    ti = mt5.terminal_info()
    print(f"   Terminal path: {ti.path}")
    print(f"   Connected: {ti.connected}")
    mt5.shutdown()
else:
    err = mt5.last_error()
    print(f"   FAILED: [{err[0]}] {err[1]}")

print()

# 2. With path
path = r"C:\Program Files\MetaTrader 5\terminal64.exe"
print(f"2. Init with path: {path}")
if os.path.exists(path):
    ok = mt5.initialize(path=path)
    if ok:
        info = mt5.account_info()
        print(f"   OK! Server: {info.server}, Login: {info.login}")
        mt5.shutdown()
    else:
        err = mt5.last_error()
        print(f"   FAILED: [{err[0]}] {err[1]}")
else:
    print(f"   File not found!")

print()

# 3. Full creds
print("3. Init with full creds (login=11701598, server=PoTrade-MT5):")
ok = mt5.initialize(
    path=path,
    login=11701598,
    password="sA7ZF5EXCLCB!",
    server="PoTrade-MT5",
)
if ok:
    info = mt5.account_info()
    print(f"   OK! Server: {info.server}, Login: {info.login}")
    mt5.shutdown()
else:
    err = mt5.last_error()
    print(f"   FAILED: [{err[0]}] {err[1]}")

print()

# 4. Search for MT5 installations
print("4. MT5 installations on disk:")
patterns = [
    r"C:\Program Files\*MetaTrader*\terminal64.exe",
    r"C:\Program Files (x86)\*MetaTrader*\terminal64.exe",
    r"C:\Program Files\*Pocket*\terminal64.exe",
    r"C:\Program Files (x86)\*Pocket*\terminal64.exe",
    r"C:\Program Files\*PoTrade*\terminal64.exe",
    os.path.expanduser(r"~\AppData\*\*MetaTrader*\terminal64.exe"),
    os.path.expanduser(r"~\Desktop\*MetaTrader*\terminal64.exe"),
]
found = set()
for pat in patterns:
    for m in glob.glob(pat):
        found.add(m)
if found:
    for f in sorted(found):
        print(f"   {f}")
else:
    print("   No extra installations found via glob")

# Also check running processes
print()
print("5. Running MT5 processes:")
try:
    import subprocess
    result = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq terminal64.exe", "/FO", "CSV", "/NH"],
        capture_output=True, text=True, timeout=5,
    )
    lines = [l.strip() for l in result.stdout.strip().split("\n") if l.strip()]
    if lines and "no tasks" not in lines[0].lower() and "INFO" not in lines[0]:
        for line in lines:
            print(f"   {line}")
    else:
        print("   terminal64.exe is NOT running!")
except Exception as e:
    print(f"   Error: {e}")
