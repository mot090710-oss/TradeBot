"""SQLite-backed FSM storage for aiogram 3.x."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiosqlite
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey


CREATE_FSM_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS fsm_state (
    storage_key TEXT PRIMARY KEY,
    state TEXT NULL,
    data_json TEXT NOT NULL
);
"""


class SQLiteFSMStorage(BaseStorage):
    """Minimal SQLite storage implementing aiogram BaseStorage contract."""

    def __init__(self, db_path: str) -> None:
        super().__init__()
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def _ensure_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            self._conn = await aiosqlite.connect(self._db_path)
            await self._conn.execute(CREATE_FSM_TABLE_SQL)
            await self._conn.commit()
        return self._conn

    @staticmethod
    def _serialize_key(key: StorageKey) -> str:
        parts = [
            str(getattr(key, "bot_id", 0) or 0),
            str(getattr(key, "chat_id", 0) or 0),
            str(getattr(key, "user_id", 0) or 0),
            str(getattr(key, "thread_id", 0) or 0),
            str(getattr(key, "business_connection_id", "") or ""),
            str(getattr(key, "destiny", "") or ""),
        ]
        return ":".join(parts)

    @staticmethod
    def _normalize_state(state: StateType = None) -> str | None:
        if state is None:
            return None
        if isinstance(state, State):
            return state.state
        return str(state)

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        conn = await self._ensure_conn()
        storage_key = self._serialize_key(key)
        state_value = self._normalize_state(state)
        async with self._lock:
            cursor = await conn.execute(
                "SELECT data_json FROM fsm_state WHERE storage_key = ?",
                (storage_key,),
            )
            row = await cursor.fetchone()
            await cursor.close()
            data_json = row[0] if row else "{}"

            await conn.execute(
                """
                INSERT INTO fsm_state(storage_key, state, data_json)
                VALUES (?, ?, ?)
                ON CONFLICT(storage_key) DO UPDATE SET
                    state = excluded.state,
                    data_json = excluded.data_json
                """,
                (storage_key, state_value, data_json),
            )
            await conn.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        conn = await self._ensure_conn()
        storage_key = self._serialize_key(key)
        async with self._lock:
            cursor = await conn.execute(
                "SELECT state FROM fsm_state WHERE storage_key = ?",
                (storage_key,),
            )
            row = await cursor.fetchone()
            await cursor.close()
        return row[0] if row else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        conn = await self._ensure_conn()
        storage_key = self._serialize_key(key)
        payload = json.dumps(data, ensure_ascii=False)
        async with self._lock:
            cursor = await conn.execute(
                "SELECT state FROM fsm_state WHERE storage_key = ?",
                (storage_key,),
            )
            row = await cursor.fetchone()
            await cursor.close()
            state_value = row[0] if row else None

            await conn.execute(
                """
                INSERT INTO fsm_state(storage_key, state, data_json)
                VALUES (?, ?, ?)
                ON CONFLICT(storage_key) DO UPDATE SET
                    state = excluded.state,
                    data_json = excluded.data_json
                """,
                (storage_key, state_value, payload),
            )
            await conn.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        conn = await self._ensure_conn()
        storage_key = self._serialize_key(key)
        async with self._lock:
            cursor = await conn.execute(
                "SELECT data_json FROM fsm_state WHERE storage_key = ?",
                (storage_key,),
            )
            row = await cursor.fetchone()
            await cursor.close()
        return json.loads(row[0]) if row and row[0] else {}

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def wait_closed(self) -> None:
        return None
