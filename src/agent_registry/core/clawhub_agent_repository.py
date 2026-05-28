"""SQLite implementation of the ClawhubAgentRepository.

Provides persistent storage and querying capabilities for uploaded agents.
"""

from datetime import datetime, timezone
import uuid
from typing import Optional, Any

import aiosqlite
import structlog

logger = structlog.get_logger("registry.core.clawhub_agent")


class SqliteClawhubAgentRepository:
    """SQLite-backed Clawhub Agent repository.

    Manages persistent metadata for uploaded agent packages inside registry.db.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def initialize(self) -> None:
        """Create the clawhub_agents table if it does not exist."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS clawhub_agents (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    file_path TEXT NOT NULL,
                    file_size INTEGER DEFAULT 0,
                    visibility TEXT DEFAULT 'private' CHECK (visibility IN ('public', 'private')),
                    uploader_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            # Create an index on visibility and uploader_id for faster lookups
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_clawhub_agents_visibility_uploader ON clawhub_agents(visibility, uploader_id)"
            )
            await db.commit()
            logger.info("clawhub_agents_table_initialized", db_path=self._db_path)

    async def create(
        self,
        name: str,
        description: str,
        file_path: str,
        file_size: int,
        visibility: str,
        uploader_id: str,
        agent_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a new Clawhub Agent record in the database."""
        now = datetime.now(timezone.utc).isoformat()
        db_id = agent_id or str(uuid.uuid4())

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO clawhub_agents (id, name, description, file_path, file_size, visibility, uploader_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (db_id, name, description, file_path, file_size, visibility, uploader_id, now, now),
            )
            await db.commit()

        logger.info("clawhub_agent_created", agent_id=db_id, name=name, uploader_id=uploader_id)
        
        # Get the complete record including uploader_name
        created_agent = await self.get(db_id)
        if created_agent is None:
            raise RuntimeError(f"Failed to retrieve newly created agent: {db_id}")
        return created_agent

    async def get(self, agent_id: str) -> Optional[dict[str, Any]]:
        """Retrieve a specific agent by ID, joining users to get uploader_name."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT 
                    a.id, a.name, a.description, a.file_path, a.file_size, a.visibility, a.uploader_id,
                    u.username AS uploader_name, a.created_at, a.updated_at
                FROM clawhub_agents a
                LEFT JOIN users u ON a.uploader_id = u.id
                WHERE a.id = ?
                """,
                (agent_id,),
            ) as cursor:
                row = await cursor.fetchone()
                if row is None:
                    return None
                result = dict(row)
                if not result.get("uploader_name"):
                    result["uploader_name"] = "unknown"
                return result

    async def list_visible(
        self,
        user_id: str,
        role: str,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        """List agents visible to a user with pagination and total count.
        
        Rules:
        - Admin role sees everything.
        - Other roles see public agents OR their own uploaded agents.
        """
        # Clamp limits
        limit = max(1, min(100, limit))
        offset = max(0, offset)

        params: list[Any] = []
        where_clauses: list[str] = []

        if role != "admin":
            where_clauses.append("(visibility = 'public' OR uploader_id = ?)")
            params.append(user_id)

        where_clause = ""
        if where_clauses:
            where_clause = "WHERE " + " AND ".join(where_clauses)

        async with aiosqlite.connect(self._db_path) as db:
            # Count total matching query
            count_sql = f"SELECT COUNT(*) FROM clawhub_agents {where_clause}"
            async with db.execute(count_sql, tuple(params)) as cursor:
                row = await cursor.fetchone()
                total = row[0] if row else 0

            # Query paginated rows
            query_sql = f"""
                SELECT 
                    a.id, a.name, a.description, a.file_path, a.file_size, a.visibility, a.uploader_id,
                    u.username AS uploader_name, a.created_at, a.updated_at
                FROM clawhub_agents a
                LEFT JOIN users u ON a.uploader_id = u.id
                {where_clause}
                ORDER BY a.created_at DESC
                LIMIT ? OFFSET ?
            """
            db.row_factory = aiosqlite.Row
            async with db.execute(query_sql, tuple(params) + (limit, offset)) as cursor:
                rows = await cursor.fetchall()
                agents = []
                for r in rows:
                    agent_dict = dict(r)
                    if not agent_dict.get("uploader_name"):
                        agent_dict["uploader_name"] = "unknown"
                    agents.append(agent_dict)

        return agents, total

    async def delete(self, agent_id: str) -> bool:
        """Delete an agent record by ID."""
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "DELETE FROM clawhub_agents WHERE id = ?",
                (agent_id,),
            ) as cursor:
                await db.commit()
                deleted = cursor.rowcount > 0

        if deleted:
            logger.info("clawhub_agent_deleted", agent_id=agent_id)
        return deleted

    async def update_visibility(self, agent_id: str, visibility: str) -> Optional[dict[str, Any]]:
        """Update visibility of an agent."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                """
                UPDATE clawhub_agents 
                SET visibility = ?, updated_at = ?
                WHERE id = ?
                """,
                (visibility, now, agent_id),
            ) as cursor:
                await db.commit()
                updated = cursor.rowcount > 0

        if updated:
            logger.info("clawhub_agent_visibility_updated", agent_id=agent_id, visibility=visibility)
            return await self.get(agent_id)
        return None
