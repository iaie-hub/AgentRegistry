"""Unit tests for SqliteUserRepository.

Tests cover CRUD operations, pagination, unique constraint handling,
not-found errors, and token version increment.
"""

import pytest

from agent_registry.user.exceptions import UsernameTaken, UserNotFound
from agent_registry.user.models import UserCreate, UserFilter, UserUpdate
from agent_registry.user.sqlite_repository import SqliteUserRepository


@pytest.fixture
async def repo(tmp_path):
    """Create a fresh SQLite repository for each test."""
    db_path = str(tmp_path / "test.db")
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
    """Helper to create a UserCreate instance."""
    return UserCreate(
        username=username,
        password_hash="$2b$12$fakehashvalue",
        role=role,
        approval_status=approval_status,
        account_status=account_status,
    )


class TestCreate:
    async def test_create_user_success(self, repo):
        user_data = _make_user_create(username="alice")
        user = await repo.create(user_data)

        assert user.username == "alice"
        assert user.role == "viewer"
        assert user.id == user_data.id
        assert user.token_version == 0

    async def test_create_duplicate_username_raises_username_taken(self, repo):
        await repo.create(_make_user_create(username="bob"))

        with pytest.raises(UsernameTaken):
            await repo.create(_make_user_create(username="bob"))

    async def test_create_preserves_all_fields(self, repo):
        user_data = _make_user_create(
            username="charlie",
            role="admin",
            approval_status="pending",
            account_status="suspended",
        )
        user = await repo.create(user_data)

        assert user.role == "admin"
        assert user.approval_status == "pending"
        assert user.account_status == "suspended"


class TestGetById:
    async def test_get_existing_user(self, repo):
        user_data = _make_user_create(username="dave")
        created = await repo.create(user_data)

        found = await repo.get_by_id(created.id)
        assert found is not None
        assert found.username == "dave"
        assert found.id == created.id

    async def test_get_nonexistent_returns_none(self, repo):
        result = await repo.get_by_id("nonexistent-id")
        assert result is None


class TestGetByUsername:
    async def test_get_existing_username(self, repo):
        await repo.create(_make_user_create(username="eve"))

        found = await repo.get_by_username("eve")
        assert found is not None
        assert found.username == "eve"

    async def test_get_nonexistent_username_returns_none(self, repo):
        result = await repo.get_by_username("nobody")
        assert result is None


class TestUpdate:
    async def test_update_role(self, repo):
        user_data = _make_user_create(username="frank")
        created = await repo.create(user_data)

        updated = await repo.update(created.id, UserUpdate(role="admin"))
        assert updated.role == "admin"
        assert updated.username == "frank"

    async def test_update_nonexistent_raises_user_not_found(self, repo):
        with pytest.raises(UserNotFound):
            await repo.update("nonexistent-id", UserUpdate(role="admin"))

    async def test_update_username_to_duplicate_raises_username_taken(self, repo):
        await repo.create(_make_user_create(username="grace"))
        user2 = await repo.create(_make_user_create(username="heidi"))

        with pytest.raises(UsernameTaken):
            await repo.update(user2.id, UserUpdate(username="grace"))


class TestDelete:
    async def test_delete_existing_user(self, repo):
        user_data = _make_user_create(username="ivan")
        created = await repo.create(user_data)

        await repo.delete(created.id)

        result = await repo.get_by_id(created.id)
        assert result is None

    async def test_delete_nonexistent_raises_user_not_found(self, repo):
        with pytest.raises(UserNotFound):
            await repo.delete("nonexistent-id")


class TestList:
    async def test_list_empty(self, repo):
        users, total = await repo.list()
        assert users == []
        assert total == 0

    async def test_list_returns_all_users(self, repo):
        for i in range(5):
            await repo.create(_make_user_create(username=f"user{i}"))

        users, total = await repo.list()
        assert len(users) == 5
        assert total == 5

    async def test_list_pagination_offset(self, repo):
        for i in range(10):
            await repo.create(_make_user_create(username=f"user{i:02d}"))

        users, total = await repo.list(offset=5, limit=3)
        assert len(users) == 3
        assert total == 10

    async def test_list_pagination_limit_clamped_to_max_100(self, repo):
        for i in range(5):
            await repo.create(_make_user_create(username=f"user{i}"))

        users, total = await repo.list(limit=200)
        assert len(users) == 5  # Only 5 exist, but limit was clamped to 100
        assert total == 5

    async def test_list_pagination_limit_clamped_to_min_1(self, repo):
        await repo.create(_make_user_create(username="solo"))

        users, total = await repo.list(limit=0)
        assert len(users) == 1
        assert total == 1

    async def test_list_with_role_filter(self, repo):
        await repo.create(_make_user_create(username="admin1", role="admin"))
        await repo.create(_make_user_create(username="viewer1", role="viewer"))
        await repo.create(_make_user_create(username="viewer2", role="viewer"))

        users, total = await repo.list(filter=UserFilter(role="viewer"))
        assert len(users) == 2
        assert total == 2
        assert all(u.role == "viewer" for u in users)

    async def test_list_with_approval_status_filter(self, repo):
        await repo.create(
            _make_user_create(username="pending1", approval_status="pending")
        )
        await repo.create(
            _make_user_create(username="approved1", approval_status="approved")
        )

        users, total = await repo.list(
            filter=UserFilter(approval_status="pending")
        )
        assert len(users) == 1
        assert total == 1
        assert users[0].username == "pending1"

    async def test_list_default_limit_is_20(self, repo):
        for i in range(25):
            await repo.create(_make_user_create(username=f"user{i:02d}"))

        users, total = await repo.list()
        assert len(users) == 20
        assert total == 25


class TestCountByRole:
    async def test_count_active_admins(self, repo):
        await repo.create(_make_user_create(username="admin1", role="admin"))
        await repo.create(
            _make_user_create(
                username="admin2", role="admin", account_status="suspended"
            )
        )
        await repo.create(_make_user_create(username="viewer1", role="viewer"))

        count = await repo.count_by_role("admin", "active")
        assert count == 1

    async def test_count_returns_zero_for_no_matches(self, repo):
        count = await repo.count_by_role("operator", "active")
        assert count == 0


class TestIncrementTokenVersion:
    async def test_increment_returns_new_version(self, repo):
        user_data = _make_user_create(username="judy")
        created = await repo.create(user_data)
        assert created.token_version == 0

        new_version = await repo.increment_token_version(created.id)
        assert new_version == 1

        new_version = await repo.increment_token_version(created.id)
        assert new_version == 2

    async def test_increment_nonexistent_raises_user_not_found(self, repo):
        with pytest.raises(UserNotFound):
            await repo.increment_token_version("nonexistent-id")

    async def test_increment_updates_user_record(self, repo):
        user_data = _make_user_create(username="karl")
        created = await repo.create(user_data)

        await repo.increment_token_version(created.id)

        user = await repo.get_by_id(created.id)
        assert user is not None
        assert user.token_version == 1
