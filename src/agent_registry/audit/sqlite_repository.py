"""SQLite implementation of the AuditLogRepository Protocol.

Provides append-only audit log persistence using aiosqlite.
No update or delete methods are exposed, ensuring audit log immutability
at the application layer.
"""

from datetime import datetime

import aiosqlite

from agent_registry.audit.models import AuditEntry


class SqliteAuditLogRepository:
    """SQLite-backed audit log repository (insert-only)."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def initialize(self) -> None:
        """Create the audit_logs table if it does not exist."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    actor_user_id TEXT NOT NULL,
                    target_user_id TEXT,
                    action_type TEXT NOT NULL,
                    action_detail TEXT,
                    source_ip TEXT
                )
                """
            )
            await db.commit()

    async def append(self, entry: AuditEntry) -> None:
        """Insert a single audit log entry. No update/delete exposed."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO audit_logs (id, timestamp, actor_user_id, target_user_id, action_type, action_detail, source_ip)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.id,
                    entry.timestamp.isoformat(),
                    entry.actor_user_id,
                    entry.target_user_id,
                    entry.action_type,
                    entry.action_detail,
                    entry.source_ip,
                ),
            )
            await db.commit()

    async def list_by_user(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[AuditEntry], int]:
        """Return audit entries where actor_user_id or target_user_id matches.

        Results are ordered by timestamp DESC with pagination.
        Returns (entries, total_count).
        """
        async with aiosqlite.connect(self._db_path) as db:
            # Get total count of matching entries
            cursor = await db.execute(
                """
                SELECT COUNT(*) FROM audit_logs
                WHERE actor_user_id = ? OR target_user_id = ?
                """,
                (user_id, user_id),
            )
            row = await cursor.fetchone()
            total = row[0] if row else 0

            # Get paginated results ordered by timestamp DESC
            cursor = await db.execute(
                """
                SELECT id, timestamp, actor_user_id, target_user_id, action_type, action_detail, source_ip
                FROM audit_logs
                WHERE actor_user_id = ? OR target_user_id = ?
                ORDER BY timestamp DESC
                LIMIT ? OFFSET ?
                """,
                (user_id, user_id, limit, offset),
            )
            rows = await cursor.fetchall()

            entries = [
                AuditEntry(
                    id=r[0],
                    timestamp=datetime.fromisoformat(r[1]),
                    actor_user_id=r[2],
                    target_user_id=r[3],
                    action_type=r[4],
                    action_detail=r[5],
                    source_ip=r[6],
                )
                for r in rows
            ]

            return entries, total
