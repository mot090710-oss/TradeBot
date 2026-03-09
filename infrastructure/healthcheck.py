"""Container healthcheck entrypoint."""

from __future__ import annotations

import os
import sqlite3
import sys


def main() -> int:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        return 1

    db_path = os.getenv("DB_PATH", "trade_oracle.db")
    try:
        connection = sqlite3.connect(db_path)
        connection.execute("SELECT 1")
        connection.close()
    except sqlite3.Error:
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

