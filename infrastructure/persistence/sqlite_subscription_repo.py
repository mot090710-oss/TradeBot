"""SQLite-backed subscription repository."""

from __future__ import annotations

import aiosqlite


class SQLiteSubscriptionRepository:
    """Stores user pair subscriptions in SQLite."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        self._db = await aiosqlite.connect(self._db_path)
        await self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                pair TEXT NOT NULL,
                mode TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(user_id, pair, mode)
            )
            """
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_sub_user ON subscriptions(user_id)"
        )
        await self._db.execute(
            "CREATE INDEX IF NOT EXISTS idx_sub_pair_mode ON subscriptions(pair, mode)"
        )
        await self._db.commit()

    async def subscribe(self, user_id: int, pair: str, mode: str) -> bool:
        assert self._db is not None
        try:
            await self._db.execute(
                "INSERT INTO subscriptions (user_id, pair, mode) VALUES (?, ?, ?)",
                (user_id, pair.upper(), mode.upper()),
            )
            await self._db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False

    async def unsubscribe(self, user_id: int, pair: str, mode: str) -> bool:
        assert self._db is not None
        cursor = await self._db.execute(
            "DELETE FROM subscriptions WHERE user_id = ? AND pair = ? AND mode = ?",
            (user_id, pair.upper(), mode.upper()),
        )
        await self._db.commit()
        return cursor.rowcount > 0

    async def get_user_subscriptions(self, user_id: int) -> list[dict[str, str]]:
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT pair, mode FROM subscriptions WHERE user_id = ? ORDER BY created_at",
            (user_id,),
        )
        rows = await cursor.fetchall()
        return [{"pair": r[0], "mode": r[1]} for r in rows]

    async def get_subscribers(self, pair: str, mode: str) -> list[int]:
        assert self._db is not None
        cursor = await self._db.execute(
            "SELECT user_id FROM subscriptions WHERE pair = ? AND mode = ?",
            (pair.upper(), mode.upper()),
        )
        rows = await cursor.fetchall()
        return [r[0] for r in rows]

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
