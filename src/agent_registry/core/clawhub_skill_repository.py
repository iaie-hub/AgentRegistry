"""SQLite implementation of the ClawhubSkillRepository.

Provides persistent storage and querying capabilities for uploaded skills.
"""

from datetime import datetime, timezone
import uuid
from typing import Optional, Any

import aiosqlite
import structlog

logger = structlog.get_logger("registry.core.clawhub_skill")


class SqliteClawhubSkillRepository:
    """SQLite-backed Clawhub Skill repository.

    Manages persistent metadata for uploaded skill packages inside registry.db.
    """

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    async def initialize(self) -> None:
        """Create the clawhub_skills table if it does not exist."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS clawhub_skills (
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
                "CREATE INDEX IF NOT EXISTS idx_clawhub_skills_visibility_uploader ON clawhub_skills(visibility, uploader_id)"
            )
            await db.commit()
            logger.info("clawhub_skills_table_initialized", db_path=self._db_path)

    async def create(
        self,
        name: str,
        description: str,
        file_path: str,
        file_size: int,
        visibility: str,
        uploader_id: str,
        skill_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """Create a new Clawhub Skill record in the database."""
        now = datetime.now(timezone.utc).isoformat()
        db_id = skill_id or str(uuid.uuid4())

        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                """
                INSERT INTO clawhub_skills (id, name, description, file_path, file_size, visibility, uploader_id, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (db_id, name, description, file_path, file_size, visibility, uploader_id, now, now),
            )
            await db.commit()

        logger.info("clawhub_skill_created", skill_id=db_id, name=name, uploader_id=uploader_id)
        
        # Get the complete record including uploader_name
        created_skill = await self.get(db_id)
        if created_skill is None:
            raise RuntimeError(f"Failed to retrieve newly created skill: {db_id}")
        return created_skill

    async def get(self, skill_id: str) -> Optional[dict[str, Any]]:
        """Retrieve a specific skill by ID, joining users to get uploader_name."""
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT 
                    s.id, s.name, s.description, s.file_path, s.file_size, s.visibility, s.uploader_id,
                    u.username AS uploader_name, s.created_at, s.updated_at
                FROM clawhub_skills s
                LEFT JOIN users u ON s.uploader_id = u.id
                WHERE s.id = ?
                """,
                (skill_id,),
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
        """List skills visible to a user with pagination and total count.
        
        Rules:
        - Admin role sees everything.
        - Other roles see public skills OR their own uploaded skills.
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
            count_sql = f"SELECT COUNT(*) FROM clawhub_skills {where_clause}"
            async with db.execute(count_sql, tuple(params)) as cursor:
                row = await cursor.fetchone()
                total = row[0] if row else 0

            # Query paginated rows
            query_sql = f"""
                SELECT 
                    s.id, s.name, s.description, s.file_path, s.file_size, s.visibility, s.uploader_id,
                    u.username AS uploader_name, s.created_at, s.updated_at
                FROM clawhub_skills s
                LEFT JOIN users u ON s.uploader_id = u.id
                {where_clause}
                ORDER BY s.created_at DESC
                LIMIT ? OFFSET ?
            """
            db.row_factory = aiosqlite.Row
            async with db.execute(query_sql, tuple(params) + (limit, offset)) as cursor:
                rows = await cursor.fetchall()
                skills = []
                for r in rows:
                    skill_dict = dict(r)
                    if not skill_dict.get("uploader_name"):
                        skill_dict["uploader_name"] = "unknown"
                    skills.append(skill_dict)

        return skills, total

    async def delete(self, skill_id: str) -> bool:
        """Delete a skill record by ID."""
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                "DELETE FROM clawhub_skills WHERE id = ?",
                (skill_id,),
            ) as cursor:
                await db.commit()
                deleted = cursor.rowcount > 0

        if deleted:
            logger.info("clawhub_skill_deleted", skill_id=skill_id)
        return deleted

    async def update_visibility(self, skill_id: str, visibility: str) -> Optional[dict[str, Any]]:
        """Update visibility of a skill."""
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(self._db_path) as db:
            async with db.execute(
                """
                UPDATE clawhub_skills 
                SET visibility = ?, updated_at = ?
                WHERE id = ?
                """,
                (visibility, now, skill_id),
            ) as cursor:
                await db.commit()
                updated = cursor.rowcount > 0

        if updated:
            logger.info("clawhub_skill_visibility_updated", skill_id=skill_id, visibility=visibility)
            return await self.get(skill_id)
        return None
