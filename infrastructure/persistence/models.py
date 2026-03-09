"""SQLite schema definitions for persistence layer."""

CREATE_SIGNALS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    pair TEXT NOT NULL,
    mode TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    direction TEXT NOT NULL,
    entry TEXT NOT NULL,
    stop_loss TEXT NOT NULL,
    take_profit TEXT NOT NULL,
    strength TEXT NOT NULL,
    score INTEGER NOT NULL,
    risk_reward_ratio TEXT NOT NULL,
    reasons_json TEXT NOT NULL,
    indicators_json TEXT NOT NULL,
    version TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

CREATE_TRADES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    signal_id INTEGER,
    user_id INTEGER NOT NULL,
    pair TEXT NOT NULL,
    mode TEXT NOT NULL,
    timeframe TEXT,
    score INTEGER,
    direction TEXT NOT NULL,
    entry TEXT NOT NULL,
    stop_loss TEXT NOT NULL,
    take_profit TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    close_price TEXT,
    pnl_r TEXT,
    opened_at TEXT NOT NULL,
    closed_at TEXT,
    expires_at TEXT
);
"""

ALTER_TRADES_ADD_TIMEFRAME_SQL = "ALTER TABLE trades ADD COLUMN timeframe TEXT"
ALTER_TRADES_ADD_SCORE_SQL = "ALTER TABLE trades ADD COLUMN score INTEGER"
ALTER_TRADES_ADD_EXPIRES_AT_SQL = "ALTER TABLE trades ADD COLUMN expires_at TEXT"

