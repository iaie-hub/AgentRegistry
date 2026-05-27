"""Property-based tests for the SQLite user repository layer.

Uses hypothesis to verify correctness properties of the persistence layer
across many randomly generated inputs.
"""

import asyncio
import string

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from agent_registry.user.exceptions import UsernameTaken, UserNotFound
from agent_registry.user.models import UserCreate, UserFilter
from agent_registry.user.sqlite_repository import SqliteUserRepository


# --- Strategies ---

# Valid usernames: 1-64 printable characters (no null bytes)
valid_username_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S"),
        blacklist_characters="\x00",
    ),
    min_size=1,
    max_size=64,
)

# Valid roles
role_st = st.sampled_from(["admin", "operator", "viewer"])

# Valid approval statuses
approval_status_st = st.sampled_from(["pending", "approved", "rejected"])

# Valid account statuses
account_status_st = st.sampled_from(["active", "suspended"])

# SQL injection patterns
sql_injection_patterns = [
    "'; DROP TABLE users; --",
    '" OR 1=1 --',
    "'; DELETE FROM users WHERE '1'='1",
    "' UNION SELECT * FROM users --",
    "'; INSERT INTO users VALUES('hack','hack','hack','admin','approved','active',0,'2024-01-01','2024-01-01'); --",
    "Robert'); DROP TABLE users;--",
    "1; UPDATE users SET role='admin' WHERE username='",
    "' OR ''='",
    "admin'--",
    "' OR 1=1#",
    "'; ATTACH DATABASE '/tmp/hack.db' AS hack; --",
]

sql_injection_st = st.sampled_from(sql_injection_patterns)


# --- Fixtures ---


@pytest.fixture
async def repo(tmp_path):
    """Create a fresh SQLite repository for each test."""
    db_path = str(tmp_path / "test_props.db")
    repository = SqliteUserRepository(db_path)
    await repository.initialize()
    yield repository
    await repository.close()


def _make_user_create(
    username: str = "testuser",
    role: str = "viewer",
    approval_status: str = "approved",
    account_status: str = "active",
) -> UserCreate:
    """Helper to create a UserCreate instance with a fake password hash."""
    return UserCreate(
        username=username,
        password_hash="$2b$12$fakehashvalueforpropertytesting",
        role=role,
        approval_status=approval_status,
        account_status=account_status,
    )


# --- Property 9: 用户名唯一性约束 ---
# Feature: user-auth-rbac, Property 9: 用户名唯一性约束
# Generate random usernames, verify duplicate creation returns UsernameTaken error
# **Validates: Requirements 7.2, 8.6**


class TestUsernameUniquenessProperty:
    """Property 9: For any username already in the store, creating another user
    with the same username must raise UsernameTaken."""

    @settings(max_examples=100)
    @given(username=valid_username_st, role=role_st)
    async def test_duplicate_username_always_raises_username_taken(
        self, username, role, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 9: 用户名唯一性约束
        # **Validates: Requirements 7.2, 8.6**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            # Create first user
            user_data = _make_user_create(username=username, role=role)
            await repo.create(user_data)

            # Attempt to create duplicate — must raise UsernameTaken
            duplicate_data = _make_user_create(username=username, role=role)
            with pytest.raises(UsernameTaken):
                await repo.create(duplicate_data)
        finally:
            await repo.close()


# --- Property 10: 用户记录 CRUD 完整性 ---
# Feature: user-auth-rbac, Property 10: 用户记录 CRUD 完整性
# Generate valid user params, verify create→read→delete lifecycle
# **Validates: Requirements 7.1, 7.5, 7.6, 8.7**


class TestUserCrudIntegrityProperty:
    """Property 10: For any valid user creation params, the create→read→delete
    lifecycle must be consistent: created user is readable with matching data,
    and after deletion, read returns None / raises UserNotFound."""

    @settings(max_examples=100)
    @given(
        username=valid_username_st,
        role=role_st,
        approval_status=approval_status_st,
        account_status=account_status_st,
    )
    async def test_create_read_delete_lifecycle(
        self,
        username,
        role,
        approval_status,
        account_status,
        tmp_path_factory,
    ):
        # Feature: user-auth-rbac, Property 10: 用户记录 CRUD 完整性
        # **Validates: Requirements 7.1, 7.5, 7.6, 8.7**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            user_data = _make_user_create(
                username=username,
                role=role,
                approval_status=approval_status,
                account_status=account_status,
            )

            # Create
            created = await repo.create(user_data)
            assert created.username == username
            assert created.role == role
            assert created.approval_status == approval_status
            assert created.account_status == account_status
            assert created.id == user_data.id
            assert created.token_version == 0

            # Read by ID
            fetched = await repo.get_by_id(created.id)
            assert fetched is not None
            assert fetched.username == username
            assert fetched.role == role
            assert fetched.approval_status == approval_status
            assert fetched.account_status == account_status

            # Read by username
            fetched_by_name = await repo.get_by_username(username)
            assert fetched_by_name is not None
            assert fetched_by_name.id == created.id

            # Delete
            await repo.delete(created.id)

            # Verify deleted
            assert await repo.get_by_id(created.id) is None
            assert await repo.get_by_username(username) is None

            # Verify delete again raises UserNotFound
            with pytest.raises(UserNotFound):
                await repo.delete(created.id)
        finally:
            await repo.close()


# --- Property 12: 分页查询正确性 ---
# Feature: user-auth-rbac, Property 12: 分页查询正确性
# Generate N records with various offset/limit, verify result count = min(limit, max(0, N-offset))
# **Validates: Requirements 8.8**


class TestPaginationCorrectnessProperty:
    """Property 12: For any N records and any offset/limit values,
    the returned result count equals min(clamped_limit, max(0, N - clamped_offset))
    where limit is clamped to [1, 100] and offset is clamped to [0, ∞)."""

    @settings(max_examples=100)
    @given(
        n=st.integers(min_value=0, max_value=50),
        offset=st.integers(min_value=-10, max_value=60),
        limit=st.integers(min_value=-5, max_value=150),
    )
    async def test_pagination_result_count_formula(
        self, n, offset, limit, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 12: 分页查询正确性
        # **Validates: Requirements 8.8**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            # Insert N users
            for i in range(n):
                await repo.create(_make_user_create(username=f"user_{i:04d}"))

            # Query with given offset/limit
            users, total = await repo.list(offset=offset, limit=limit)

            # Verify total count
            assert total == n

            # Calculate expected result count
            clamped_limit = max(1, min(100, limit))
            clamped_offset = max(0, offset)
            expected_count = min(clamped_limit, max(0, n - clamped_offset))

            assert len(users) == expected_count
        finally:
            await repo.close()


# --- Property 13: SQL 注入防护 ---
# Feature: user-auth-rbac, Property 13: SQL 注入防护
# Generate strings with SQL injection patterns as username/password, verify database state unchanged
# **Validates: Requirements 8.5**


class TestSqlInjectionProtectionProperty:
    """Property 13: For any string containing SQL injection patterns used as
    username or password_hash, the database state remains unaffected — no tables
    dropped, no unauthorized records created or modified."""

    @settings(max_examples=100)
    @given(injection=sql_injection_st, role=role_st)
    async def test_sql_injection_in_username_is_safe(
        self, injection, role, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 13: SQL 注入防护
        # **Validates: Requirements 8.5**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            # Create a sentinel user to verify table integrity
            sentinel = _make_user_create(username="sentinel_user", role="viewer")
            await repo.create(sentinel)

            # Attempt to create user with injection pattern as username
            # Truncate to 64 chars to satisfy model constraint
            safe_username = injection[:64]
            # Skip if it collides with sentinel
            assume(safe_username != "sentinel_user")

            injection_user = _make_user_create(username=safe_username, role=role)
            try:
                await repo.create(injection_user)
            except (UsernameTaken, Exception):
                # Some injection strings may cause constraint violations — that's fine
                pass

            # Verify the users table still exists and sentinel is intact
            found = await repo.get_by_username("sentinel_user")
            assert found is not None
            assert found.username == "sentinel_user"
            assert found.role == "viewer"

            # Verify total count is reasonable (1 or 2, not more)
            _, total = await repo.list(limit=100)
            assert total <= 2
        finally:
            await repo.close()

    @settings(max_examples=100)
    @given(injection=sql_injection_st)
    async def test_sql_injection_in_password_hash_is_safe(
        self, injection, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 13: SQL 注入防护
        # **Validates: Requirements 8.5**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            # Create a sentinel user
            sentinel = _make_user_create(username="sentinel_user", role="viewer")
            await repo.create(sentinel)

            # Create user with injection pattern as password_hash
            user_data = UserCreate(
                username="injection_test_user",
                password_hash=injection,
                role="viewer",
                approval_status="approved",
                account_status="active",
            )
            try:
                await repo.create(user_data)
            except Exception:
                pass

            # Verify sentinel is still intact
            found = await repo.get_by_username("sentinel_user")
            assert found is not None
            assert found.username == "sentinel_user"

            # Verify table integrity — no extra unauthorized records
            _, total = await repo.list(limit=100)
            assert total <= 2
        finally:
            await repo.close()

    @settings(max_examples=100)
    @given(injection=sql_injection_st)
    async def test_sql_injection_in_get_by_username_is_safe(
        self, injection, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 13: SQL 注入防护
        # **Validates: Requirements 8.5**
        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")
        repo = SqliteUserRepository(db_path)
        await repo.initialize()
        try:
            # Create a sentinel user
            sentinel = _make_user_create(username="sentinel_user", role="viewer")
            await repo.create(sentinel)

            # Query with injection pattern — should return None, not all users
            result = await repo.get_by_username(injection)
            # Result should be None (no user with that exact username)
            # or the injection string if it was previously inserted
            if result is not None:
                assert result.username == injection

            # Verify sentinel still intact
            found = await repo.get_by_username("sentinel_user")
            assert found is not None

            # Verify no data corruption
            _, total = await repo.list(limit=100)
            assert total == 1  # Only sentinel
        finally:
            await repo.close()
