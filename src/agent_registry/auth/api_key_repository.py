"""SQLite implementation of the ApiKeyRepository.

Provides persistent storage for API keys and query capabilities.
"""

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Optional

import aiosqlite
import structlog

logger = structlog.get_logger("registry.auth.api_key")


class SqliteApiKeyRepository:
    """SQLite-backed API key repository.

    Manages persistent metadata and keys for users inside registry.db.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def initialize(self) -> None:
        """Create the api_keys table if it does not exist."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS api_keys (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    key_value TEXT UNIQUE NOT NULL,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT
                )
                """
            )
            await db.commit()
            logger.info("api_keys_table_initialized", db_path=self._db_path)

    async def create(self, name: str, user_id: str, key_value: str) -> dict:
        """Create a new API Key record in the SQLite database."""
        now = datetime.now(timezone.utc).isoformat()
        key_id = str(uuid.uuid4())
        
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO api_keys (id, name, key_value, user_id, created_at, last_used_at)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                (key_id, name, key_value, user_id, now),
            )
            await db.commit()
            
        logger.info("api_key_created", key_id=key_id, user_id=user_id)
        return {
            "id": key_id,
            "name": name,
            "key_value": key_value,
            "user_id": user_id,
            "created_at": now,
            "last_used_at": None,
        }

    async def list_by_user(self, user_id: str) -> list[dict]:
        """Retrieve all API keys owned by a specific user."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, name, key_value, user_id, created_at, last_used_at FROM api_keys WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def delete(self, key_id: str, user_id: str) -> bool:
        """Delete an API Key for a user."""
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "DELETE FROM api_keys WHERE id = ? AND user_id = ?",
                (key_id, user_id),
            ) as cursor:
                await db.commit()
                deleted = cursor.rowcount > 0
                
        if deleted:
            logger.info("api_key_deleted", key_id=key_id, user_id=user_id)
        return deleted

    async def reset(self, key_id: str, user_id: str, new_key_value: str) -> Optional[dict]:
        """Reset an existing API key value with a newly generated one."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, name, created_at FROM api_keys WHERE id = ? AND user_id = ?",
                (key_id, user_id),
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
            
            await db.execute(
                "UPDATE api_keys SET key_value = ?, last_used_at = NULL WHERE id = ? AND user_id = ?",
                (new_key_value, key_id, user_id),
            )
            await db.commit()
            
        logger.info("api_key_reset", key_id=key_id, user_id=user_id)
        return {
            "id": row["id"],
            "name": row["name"],
            "key_value": new_key_value,
            "user_id": user_id,
            "created_at": row["created_at"],
            "last_used_at": None,
        }

    async def get_by_key(self, key_value: str) -> Optional[dict]:
        """Retrieve API key details by its value."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, name, key_value, user_id, created_at, last_used_at FROM api_keys WHERE key_value = ?",
                (key_value,),
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                return dict(row)

    async def get_all_active_keys(self) -> list[dict]:
        """Retrieve all active keys inside the system (used on startup caching)."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, name, key_value, user_id, created_at, last_used_at FROM api_keys"
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def touch_key(self, key_value: str) -> None:
        """Asynchronously touch the last_used_at timestamp on successful API calls."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE api_keys SET last_used_at = ? WHERE key_value = ?",
                (now, key_value),
            )
            await db.commit()
        logger.debug("api_key_touched", key_value_prefix=key_value[:12])
