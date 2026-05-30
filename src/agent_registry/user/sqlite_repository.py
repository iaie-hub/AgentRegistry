"""SQLite implementation of the UserRepository Protocol.

Provides async user persistence using aiosqlite with:
- Auto-creation of `users` table in the main (registry) database
- Auto-creation of `login_attempts` table in the log database
- Parameterized queries for SQL injection prevention
- Pagination with offset/limit (default 20, max 100)
- Domain-specific error handling (UsernameTaken, UserNotFound)

Database split:
- registry.db: users (business data)
- registry_log.db: login_attempts (ephemeral, can be safely purged)
"""

import sqlite3
from datetime import UTC, datetime
from typing import Optional

import aiosqlite

from agent_registry.user.exceptions import UsernameTaken, UserNotFound
from agent_registry.user.models import User, UserCreate, UserFilter, UserUpdate


class SqliteUserRepository:
    """SQLite-backed user repository.

    Uses two databases:
    - Main db (db_path): stores the `users` table (business data)
    - Log db (log_db_path): stores the `login_attempts` table (ephemeral)
    """

    def __init__(self, db_path: str, log_db_path: str | None = None) -> None:
        self._db_path = db_path
        self._log_db_path = log_db_path or db_path
        self._db: Optional[aiosqlite.Connection] = None
        self._log_db: Optional[aiosqlite.Connection] = None

    async def initialize(self) -> None:
        """Create database tables if they don't exist.

        - `users` table in the main database (registry.db)
        - `login_attempts` table in the log database (registry_log.db)

        Must be called before any repository operations.
        """
        self._db = await aiosqlite.connect(self._db_path)
        self._db.row_factory = aiosqlite.Row

        await self._db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('admin', 'operator', 'viewer')),
                approval_status TEXT NOT NULL DEFAULT 'approved'
                    CHECK (approval_status IN ('pending', 'approved', 'rejected')),
                account_status TEXT NOT NULL DEFAULT 'active'
                    CHECK (account_status IN ('active', 'suspended')),
                token_version INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        await self._db.commit()

        # Login attempts go to the log database
        self._log_db = await aiosqlite.connect(self._log_db_path)
        await self._log_db.execute("""
            CREATE TABLE IF NOT EXISTS login_attempts (
                username TEXT NOT NULL,
                attempt_time TEXT NOT NULL,
                success INTEGER NOT NULL
            )
        """)
        await self._log_db.commit()

    async def close(self) -> None:
        """Close database connections."""
        if self._db:
            await self._db.close()
            self._db = None
        if self._log_db:
            await self._log_db.close()
            self._log_db = None

    def _row_to_user(self, row: aiosqlite.Row) -> User:
        """Convert a database row to a User domain model."""
        return User(
            id=row["id"],
            username=row["username"],
            password_hash=row["password_hash"],
            role=row["role"],
            approval_status=row["approval_status"],
            account_status=row["account_status"],
            token_version=row["token_version"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def create(self, user: UserCreate) -> User:
        """Create a new user record.

        Raises:
            UsernameTaken: If the username already exists.
        """
        assert self._db is not None, "Repository not initialized"

        now = user.created_at.isoformat()
        try:
            await self._db.execute(
                """
                INSERT INTO users (id, username, password_hash, role,
                                   approval_status, account_status,
                                   token_version, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user.id,
                    user.username,
                    user.password_hash,
                    user.role,
                    user.approval_status,
                    user.account_status,
                    user.token_version,
                    now,
                    now,
                ),
            )
            await self._db.commit()
        except sqlite3.IntegrityError as e:
            if "UNIQUE constraint failed: users.username" in str(e):
                raise UsernameTaken() from e
            raise  # pragma: no cover

        return User(
            id=user.id,
            username=user.username,
            password_hash=user.password_hash,
            role=user.role,
            approval_status=user.approval_status,
            account_status=user.account_status,
            token_version=user.token_version,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    async def get_by_id(self, user_id: str) -> Optional[User]:
        """Retrieve a user by their unique ID.

        Returns None if not found.
        """
        assert self._db is not None, "Repository not initialized"

        async with self._db.execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            return self._row_to_user(row)

    async def get_by_username(self, username: str) -> Optional[User]:
        """Retrieve a user by their username.

        Returns None if not found.
        """
        assert self._db is not None, "Repository not initialized"

        async with self._db.execute(
            "SELECT * FROM users WHERE username = ?", (username,)
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            return self._row_to_user(row)

    async def update(self, user_id: str, data: UserUpdate) -> User:
        """Update a user record with partial data.

        Only fields set (non-None) in data are applied.

        Raises:
            UserNotFound: If the user_id does not exist.
            UsernameTaken: If updating username to one that already exists.
        """
        assert self._db is not None, "Repository not initialized"

        # Build SET clause dynamically from non-None fields
        fields: list[str] = []
        values: list[object] = []

        update_data = data.model_dump(exclude_none=True)
        # Always include updated_at
        if "updated_at" not in update_data:
            update_data["updated_at"] = datetime.now(UTC)

        for field, value in update_data.items():
            fields.append(f"{field} = ?")
            if isinstance(value, datetime):
                values.append(value.isoformat())
            else:
                values.append(value)

        if not fields:
            # Nothing to update, just return current state
            user = await self.get_by_id(user_id)
            if user is None:
                raise UserNotFound()
            return user

        values.append(user_id)

        try:
            async with self._db.execute(
                f"UPDATE users SET {', '.join(fields)} WHERE id = ?",
                tuple(values),
            ) as cursor:
                if cursor.rowcount == 0:
                    raise UserNotFound()
            await self._db.commit()
        except sqlite3.IntegrityError as e:
            if "UNIQUE constraint failed: users.username" in str(e):
                raise UsernameTaken() from e
            raise  # pragma: no cover

        user = await self.get_by_id(user_id)
        if user is None:
            raise UserNotFound()  # pragma: no cover
        return user

    async def delete(self, user_id: str) -> None:
        """Delete a user record.

        Raises:
            UserNotFound: If the user_id does not exist.
        """
        assert self._db is not None, "Repository not initialized"

        async with self._db.execute(
            "DELETE FROM users WHERE id = ?", (user_id,)
        ) as cursor:
            if cursor.rowcount == 0:
                raise UserNotFound()
        await self._db.commit()

    async def list(
        self,
        offset: int = 0,
        limit: int = 20,
        filter: Optional[UserFilter] = None,
    ) -> tuple[list[User], int]:
        """List users with pagination and optional filtering.

        Args:
            offset: Number of records to skip (default 0).
            limit: Maximum records to return, clamped to 1-100 (default 20).
            filter: Optional filter criteria.

        Returns:
            Tuple of (user list, total count matching filter).
        """
        assert self._db is not None, "Repository not initialized"

        # Clamp limit to 1-100 range
        limit = max(1, min(100, limit))
        offset = max(0, offset)

        # Build WHERE clause from filter
        conditions: list[str] = []
        params: list[object] = []

        if filter is not None:
            if filter.role is not None:
                conditions.append("role = ?")
                params.append(filter.role)
            if filter.approval_status is not None:
                conditions.append("approval_status = ?")
                params.append(filter.approval_status)
            if filter.account_status is not None:
                conditions.append("account_status = ?")
                params.append(filter.account_status)

        where_clause = ""
        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        # Get total count
        count_sql = f"SELECT COUNT(*) FROM users {where_clause}"
        async with self._db.execute(count_sql, tuple(params)) as cursor:
            row = await cursor.fetchone()
            total = row[0] if row else 0

        # Get paginated results
        query_sql = (
            f"SELECT * FROM users {where_clause} "
            f"ORDER BY created_at DESC LIMIT ? OFFSET ?"
        )
        query_params = tuple(params) + (limit, offset)

        async with self._db.execute(query_sql, query_params) as cursor:
            rows = await cursor.fetchall()
            users = [self._row_to_user(row) for row in rows]

        return users, total

    async def count_by_role(
        self, role: str, account_status: str = "active"
    ) -> int:
        """Count users with a specific role and account status.

        Useful for last-admin protection checks.
        """
        assert self._db is not None, "Repository not initialized"

        async with self._db.execute(
            "SELECT COUNT(*) FROM users WHERE role = ? AND account_status = ?",
            (role, account_status),
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def record_login_attempt(
        self, username: str, success: bool
    ) -> None:
        """Record a login attempt for lockout tracking.

        Stored in the log database (registry_log.db).

        Args:
            username: The username that was attempted.
            success: Whether the attempt was successful.
        """
        assert self._log_db is not None, "Repository not initialized"

        now = datetime.now(UTC).isoformat()
        await self._log_db.execute(
            "INSERT INTO login_attempts (username, attempt_time, success) VALUES (?, ?, ?)",
            (username, now, 1 if success else 0),
        )
        await self._log_db.commit()

    async def get_failed_attempts_count(
        self, username: str, window_minutes: int = 15
    ) -> int:
        """Count failed login attempts within a time window.

        Reads from the log database (registry_log.db).

        Args:
            username: The username to check.
            window_minutes: The lookback window in minutes (default 15).

        Returns:
            Number of failed attempts in the window.
        """
        assert self._log_db is not None, "Repository not initialized"

        from datetime import timedelta

        cutoff = (datetime.now(UTC) - timedelta(minutes=window_minutes)).isoformat()
        async with self._log_db.execute(
            """
            SELECT COUNT(*) FROM login_attempts
            WHERE username = ? AND success = 0 AND attempt_time > ?
            """,
            (username, cutoff),
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def count(self) -> int:
        """Return the total number of user records.

        Used by init_guard to determine if the system has been initialized.
        """
        assert self._db is not None, "Repository not initialized"

        async with self._db.execute("SELECT COUNT(*) FROM users") as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

    async def increment_token_version(self, user_id: str) -> int:
        """Increment the token_version for a user, invalidating all existing tokens.

        Returns the new token_version value.

        Raises:
            UserNotFound: If the user_id does not exist.
        """
        assert self._db is not None, "Repository not initialized"

        now = datetime.now(UTC).isoformat()
        async with self._db.execute(
            """
            UPDATE users
            SET token_version = token_version + 1, updated_at = ?
            WHERE id = ?
            """,
            (now, user_id),
        ) as cursor:
            if cursor.rowcount == 0:
                raise UserNotFound()
        await self._db.commit()

        # Return the new version
        async with self._db.execute(
            "SELECT token_version FROM users WHERE id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                raise UserNotFound()  # pragma: no cover
            return row[0]
