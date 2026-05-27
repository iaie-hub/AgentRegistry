"""SQLite implementation of the ActiveTokenRepository.

Provides persistent storage for active JWT token identifiers (jti) and
supports sliding window expiration by maintaining a last_active_at timestamp.
Uses an in-memory dictionary for high-performance updates and syncs to the
database periodically.
"""

import asyncio
from datetime import datetime, timezone, timedelta

import aiosqlite
import structlog

logger = structlog.get_logger("registry.auth.token")


class SqliteActiveTokenRepository:
    """SQLite-backed active token repository with in-memory caching.

    Maintains active JWT IDs in memory for fast lookup and sliding window updates.
    Periodic tasks handle syncing memory to the database and expiring old tokens.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path
        # Dictionary mapping jti -> last_active_at (ISO string)
        self._memory_tokens: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """Create table and load existing tokens into memory."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS active_tokens (
                    jti TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    last_active_at TEXT NOT NULL,
                    ip_address TEXT
                )
                """
            )
            # Add ip_address column if it does not exist (migration helper)
            cursor = await db.execute("PRAGMA table_info(active_tokens)")
            columns = await cursor.fetchall()
            if not any(col[1] == "ip_address" for col in columns):
                await db.execute("ALTER TABLE active_tokens ADD COLUMN ip_address TEXT")
            await db.commit()

            # Rebuild memory state from DB
            now = datetime.now(timezone.utc).isoformat()
            cursor = await db.execute("SELECT jti FROM active_tokens")
            rows = await cursor.fetchall()
            
            async with self._lock:
                for row in rows:
                    jti = row[0]
                    self._memory_tokens[jti] = now

            # Sync the reset times back to DB so online state isn't lost
            await self.sync_to_db()

    async def add_token(self, jti: str, user_id: str, ip_address: str | None = None) -> None:
        """Register a new token as active (in memory and DB)."""
        now = datetime.now(timezone.utc).isoformat()
        
        async with self._lock:
            self._memory_tokens[jti] = now

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT OR REPLACE INTO active_tokens (jti, user_id, created_at, last_active_at, ip_address)
                VALUES (?, ?, ?, ?, ?)
                """,
                (jti, user_id, now, now, ip_address),
            )
            await db.commit()

    async def touch_and_validate(self, jti: str, window_minutes: int = 30) -> bool:
        """Check if a token is active and within the sliding window, and refresh it."""
        now_dt = datetime.now(timezone.utc)
        cutoff_dt = now_dt - timedelta(minutes=window_minutes)
        cutoff = cutoff_dt.isoformat()
        now = now_dt.isoformat()

        async with self._lock:
            last_active = self._memory_tokens.get(jti)
            
            if last_active is None or last_active < cutoff:
                # Expired or logged out
                return False
                
            # Token is valid, refresh it
            self._memory_tokens[jti] = now
            return True

    async def remove_token(self, jti: str) -> None:
        """Remove a token (e.g., during logout) from memory and DB."""
        async with self._lock:
            self._memory_tokens.pop(jti, None)

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "DELETE FROM active_tokens WHERE jti = ?",
                (jti,),
            )
            await db.commit()

    async def sync_to_db(self) -> None:
        """Batch update the database with the last_active_at from memory."""
        async with self._lock:
            updates = [(last_active, jti) for jti, last_active in self._memory_tokens.items()]

        if not updates:
            return

        async with aiosqlite.connect(self._db_path) as db:
            await db.executemany(
                "UPDATE active_tokens SET last_active_at = ? WHERE jti = ?",
                updates
            )
            await db.commit()
            logger.debug("token_sync_completed", updated_count=len(updates))

    async def cleanup_expired(self, window_minutes: int = 30) -> int:
        """Remove tokens older than 30 minutes from memory and DB."""
        cutoff_dt = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        cutoff = cutoff_dt.isoformat()
        
        expired_jtis = []
        async with self._lock:
            for jti, last_active in list(self._memory_tokens.items()):
                if last_active < cutoff:
                    expired_jtis.append(jti)
                    del self._memory_tokens[jti]

        if not expired_jtis:
            return 0

        # Remove them from DB as well
        async with aiosqlite.connect(self._db_path) as db:
            # Create a placeholder string like "?, ?, ?"
            placeholders = ",".join(["?"] * len(expired_jtis))
            cursor = await db.execute(
                f"DELETE FROM active_tokens WHERE jti IN ({placeholders})",
                expired_jtis
            )
            await db.commit()
            removed = cursor.rowcount
            logger.debug("token_cleanup_completed", removed_count=removed)
            return removed

    async def run_periodic_tasks(self) -> None:
        """Background loop to periodically cleanup and sync tokens."""
        import time
        last_sync = time.time()
        
        try:
            while True:
                await asyncio.sleep(60)  # Check every minute
                
                # Cleanup expired (30 mins default)
                await self.cleanup_expired(window_minutes=30)
                
                # Sync every 10 minutes
                now = time.time()
                if now - last_sync >= 600:
                    await self.sync_to_db()
                    last_sync = now
        except asyncio.CancelledError:
            logger.info("token_sync_task_cancelled")
            # The sync_to_db is handled on shutdown externally
            raise

    async def get_sessions_by_user(self, user_id: str) -> list[dict]:
        """Get all active sessions for a given user from the DB."""
        await self.cleanup_expired(window_minutes=30)
        
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT jti, created_at, last_active_at, ip_address FROM active_tokens WHERE user_id = ? ORDER BY created_at DESC",
                (user_id,),
            ) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_online_user_ids(self) -> set[str]:
        """Get the set of all user IDs that currently have active sessions."""
        await self.cleanup_expired(window_minutes=30)
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute("SELECT DISTINCT user_id FROM active_tokens") as cursor:
                rows = await cursor.fetchall()
                return {row[0] for row in rows}
