"""Unit tests for SqliteTokenBlocklistRepository."""

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository


@pytest.fixture
async def repo(tmp_path: Path) -> SqliteTokenBlocklistRepository:
    """Create an initialized blocklist repository with a temp database."""
    db_path = str(tmp_path / "test_blocklist.db")
    repository = SqliteTokenBlocklistRepository(db_path)
    await repository.initialize()
    return repository


async def test_initialize_creates_table(tmp_path: Path) -> None:
    """Table creation is idempotent — calling initialize twice does not error."""
    db_path = str(tmp_path / "test.db")
    repo = SqliteTokenBlocklistRepository(db_path)
    await repo.initialize()
    await repo.initialize()  # Should not raise


async def test_add_and_exists(repo: SqliteTokenBlocklistRepository) -> None:
    """A jti added to the blocklist should be found by exists()."""
    jti = "test-jti-001"
    expires_at = datetime.now(timezone.utc) + timedelta(hours=24)

    assert await repo.exists(jti) is False
    await repo.add(jti, expires_at)
    assert await repo.exists(jti) is True


async def test_exists_returns_false_for_unknown_jti(
    repo: SqliteTokenBlocklistRepository,
) -> None:
    """exists() returns False for a jti that was never added."""
    assert await repo.exists("nonexistent-jti") is False


async def test_add_duplicate_jti_is_idempotent(
    repo: SqliteTokenBlocklistRepository,
) -> None:
    """Adding the same jti twice does not raise an error."""
    jti = "duplicate-jti"
    expires_at = datetime.now(timezone.utc) + timedelta(hours=24)

    await repo.add(jti, expires_at)
    await repo.add(jti, expires_at)  # Should not raise
    assert await repo.exists(jti) is True


async def test_cleanup_expired_removes_old_entries(
    repo: SqliteTokenBlocklistRepository,
) -> None:
    """cleanup_expired() removes entries whose expires_at is in the past."""
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    future = datetime.now(timezone.utc) + timedelta(hours=24)

    await repo.add("expired-jti", past)
    await repo.add("valid-jti", future)

    removed = await repo.cleanup_expired()
    assert removed == 1
    assert await repo.exists("expired-jti") is False
    assert await repo.exists("valid-jti") is True


async def test_cleanup_expired_returns_zero_when_nothing_to_clean(
    repo: SqliteTokenBlocklistRepository,
) -> None:
    """cleanup_expired() returns 0 when all entries are still valid."""
    future = datetime.now(timezone.utc) + timedelta(hours=24)
    await repo.add("still-valid", future)

    removed = await repo.cleanup_expired()
    assert removed == 0


async def test_cleanup_expired_on_empty_table(
    repo: SqliteTokenBlocklistRepository,
) -> None:
    """cleanup_expired() returns 0 on an empty blocklist."""
    removed = await repo.cleanup_expired()
    assert removed == 0


async def test_multiple_entries(repo: SqliteTokenBlocklistRepository) -> None:
    """Multiple distinct jtis can be stored and queried independently."""
    future = datetime.now(timezone.utc) + timedelta(hours=24)

    for i in range(5):
        await repo.add(f"jti-{i}", future)

    for i in range(5):
        assert await repo.exists(f"jti-{i}") is True

    assert await repo.exists("jti-99") is False
