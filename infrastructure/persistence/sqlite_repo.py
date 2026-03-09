"""SQLite repository for signal history and paper trades."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any

import aiosqlite

from domain.interfaces.repository import SignalRepository
from domain.models.signal import Signal
from infrastructure.persistence.models import (
    CREATE_SIGNALS_TABLE_SQL,
    CREATE_TRADES_TABLE_SQL,
    ALTER_TRADES_ADD_TIMEFRAME_SQL,
    ALTER_TRADES_ADD_SCORE_SQL,
    ALTER_TRADES_ADD_EXPIRES_AT_SQL,
)


class SQLiteSignalRepository(SignalRepository):
    """Signal repository implementation over SQLite."""

    def __init__(self, db_path: str, logger: logging.Logger) -> None:
        self._db_path = db_path
        self._logger = logger
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def init(self) -> None:
        self._conn = await aiosqlite.connect(self._db_path)
        await self._conn.execute(CREATE_SIGNALS_TABLE_SQL)
        await self._conn.execute(CREATE_TRADES_TABLE_SQL)
        # Migrate existing tables: add new columns if missing
        for alter_sql in (
            ALTER_TRADES_ADD_TIMEFRAME_SQL,
            ALTER_TRADES_ADD_SCORE_SQL,
            ALTER_TRADES_ADD_EXPIRES_AT_SQL,
        ):
            try:
                await self._conn.execute(alter_sql)
            except Exception:
                pass  # Column already exists
        await self._conn.commit()

    async def save_signal(self, user_id: int, signal: Signal) -> int:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        indicators_payload = {
            key: (str(value) if isinstance(value, Decimal) else value)
            for key, value in signal.indicators_snapshot.items()
        }

        query = """
        INSERT INTO signals (
            user_id, pair, mode, timeframe, direction, entry, stop_loss, take_profit,
            strength, score, risk_reward_ratio, reasons_json, indicators_json, version, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        params = (
            user_id,
            signal.pair,
            signal.mode,
            signal.timeframe,
            signal.direction,
            str(signal.entry),
            str(signal.stop_loss),
            str(signal.take_profit),
            signal.strength,
            signal.score,
            str(signal.risk_reward_ratio),
            json.dumps(signal.reasons, ensure_ascii=False),
            json.dumps(indicators_payload, ensure_ascii=False),
            signal.version,
            signal.created_at.isoformat(),
        )
        async with self._lock:
            cursor = await self._conn.execute(query, params)
            await self._conn.commit()
            signal_id = cursor.lastrowid
            await cursor.close()
        return int(signal_id)

    async def get_last_signal(self, user_id: int, mode: str) -> Signal | None:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        query = """
        SELECT pair, mode, timeframe, direction, entry, stop_loss, take_profit, strength,
               score, risk_reward_ratio, reasons_json, indicators_json, version, created_at
        FROM signals
        WHERE user_id = ? AND mode = ?
        ORDER BY id DESC
        LIMIT 1
        """
        async with self._lock:
            cursor = await self._conn.execute(query, (user_id, mode))
            row = await cursor.fetchone()
            await cursor.close()

        if row is None:
            return None

        indicators_raw = json.loads(row[11])
        indicators: dict[str, Decimal | float | str | int | bool] = {}
        for key, value in indicators_raw.items():
            if isinstance(value, str):
                try:
                    indicators[key] = Decimal(value)
                except Exception:
                    indicators[key] = value
            else:
                indicators[key] = value

        return Signal(
            pair=row[0],
            mode=row[1],
            timeframe=row[2],
            direction=row[3],
            entry=Decimal(row[4]),
            stop_loss=Decimal(row[5]),
            take_profit=Decimal(row[6]),
            strength=row[7],
            score=int(row[8]),
            risk_reward_ratio=Decimal(row[9]),
            reasons=list(json.loads(row[10])),
            indicators_snapshot=indicators,
            version=row[12],
            created_at=datetime.fromisoformat(row[13]),
        )

    @staticmethod
    def _calc_expires_at(mode: str, timeframe: str, opened_at: datetime) -> str | None:
        """Calculate expiration time for scalp trades based on timeframe."""
        if mode != "SCALP":
            return None
        import re
        m = re.fullmatch(r"(\d+)(s|m|h)", timeframe)
        if not m:
            return None
        value, unit = int(m.group(1)), m.group(2)
        from datetime import timedelta
        delta_map = {"s": timedelta(seconds=value), "m": timedelta(minutes=value), "h": timedelta(hours=value)}
        expires = opened_at + delta_map.get(unit, timedelta(minutes=value))
        return expires.isoformat()

    async def open_trade(self, user_id: int, signal: Signal) -> int:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        now = datetime.now(timezone.utc)
        expires_at = self._calc_expires_at(signal.mode, signal.timeframe, now)

        query = """
        INSERT INTO trades (
            user_id, pair, mode, timeframe, score, direction, entry, stop_loss, take_profit,
            status, opened_at, expires_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
        """
        params = (
            user_id,
            signal.pair,
            signal.mode,
            signal.timeframe,
            signal.score,
            signal.direction,
            str(signal.entry),
            str(signal.stop_loss),
            str(signal.take_profit),
            now.isoformat(),
            expires_at,
        )
        async with self._lock:
            cursor = await self._conn.execute(query, params)
            await self._conn.commit()
            trade_id = cursor.lastrowid
            await cursor.close()
        return int(trade_id)

    async def get_open_trades(self, user_id: int) -> list[dict[str, Any]]:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        query = """
        SELECT id, pair, direction, entry, stop_loss, take_profit, mode, opened_at
        FROM trades
        WHERE user_id = ? AND status = 'OPEN'
        ORDER BY id DESC
        """
        async with self._lock:
            cursor = await self._conn.execute(query, (user_id,))
            rows = await cursor.fetchall()
            await cursor.close()

        return [
            {
                "id": r[0],
                "pair": r[1],
                "direction": r[2],
                "entry": r[3],
                "stop_loss": r[4],
                "take_profit": r[5],
                "mode": r[6],
                "opened_at": r[7],
            }
            for r in rows
        ]

    async def get_all_open_trades(self) -> list[dict[str, Any]]:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        query = """
        SELECT id, user_id, pair, direction, entry, stop_loss, take_profit,
               mode, opened_at, timeframe, score, expires_at
        FROM trades
        WHERE status = 'OPEN'
        ORDER BY id
        """
        async with self._lock:
            cursor = await self._conn.execute(query)
            rows = await cursor.fetchall()
            await cursor.close()

        return [
            {
                "id": r[0],
                "user_id": r[1],
                "pair": r[2],
                "direction": r[3],
                "entry": r[4],
                "stop_loss": r[5],
                "take_profit": r[6],
                "mode": r[7],
                "opened_at": r[8],
                "timeframe": r[9],
                "score": r[10],
                "expires_at": r[11],
            }
            for r in rows
        ]

    async def close_trade(
        self, trade_id: int, status: str, close_price: str, pnl_r: str
    ) -> None:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        now = datetime.now(timezone.utc).isoformat()
        query = """
        UPDATE trades
        SET status = ?, close_price = ?, pnl_r = ?, closed_at = ?
        WHERE id = ?
        """
        async with self._lock:
            await self._conn.execute(query, (status, close_price, pnl_r, now, trade_id))
            await self._conn.commit()

    async def get_user_stats(self, user_id: int) -> dict[str, Any]:
        if self._conn is None:
            raise RuntimeError("Repository is not initialized")

        async with self._lock:
            cursor = await self._conn.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ? AND status != 'OPEN'",
                (user_id,),
            )
            total = (await cursor.fetchone())[0]
            await cursor.close()

            cursor = await self._conn.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ? AND status = 'WIN'",
                (user_id,),
            )
            wins = (await cursor.fetchone())[0]
            await cursor.close()

            cursor = await self._conn.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ? AND status = 'LOSS'",
                (user_id,),
            )
            losses = (await cursor.fetchone())[0]
            await cursor.close()

            cursor = await self._conn.execute(
                "SELECT COUNT(*) FROM trades WHERE user_id = ? AND status = 'OPEN'",
                (user_id,),
            )
            open_count = (await cursor.fetchone())[0]
            await cursor.close()

            cursor = await self._conn.execute(
                "SELECT AVG(CAST(pnl_r AS REAL)) FROM trades WHERE user_id = ? AND status != 'OPEN' AND pnl_r IS NOT NULL",
                (user_id,),
            )
            avg_pnl = (await cursor.fetchone())[0] or 0.0
            await cursor.close()

        winrate = (wins / total * 100) if total > 0 else 0.0
        return {
            "total": total,
            "wins": wins,
            "losses": losses,
            "open": open_count,
            "winrate": winrate,
            "avg_pnl": avg_pnl,
        }

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

