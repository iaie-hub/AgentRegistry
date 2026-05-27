"""Unit tests for SqliteAuditLogRepository.

Validates:
- Table auto-creation on initialize()
- append() inserts entries correctly (insert-only)
- list_by_user() returns entries where actor_user_id or target_user_id matches
- Pagination (offset/limit) works correctly
- Parameterized queries prevent SQL injection
"""

import tempfile
from datetime import UTC, datetime

import pytest

from agent_registry.audit.models import AuditEntry
from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository


@pytest.fixture
async def repo():
    """Create a temporary SQLite audit log repository."""
    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        repository = SqliteAuditLogRepository(f.name)
        await repository.initialize()
        yield repository


async def test_initialize_creates_table(repo: SqliteAuditLogRepository):
    """Table should exist after initialize()."""
    # If we can append without error, the table exists
    entry = AuditEntry(
        actor_user_id="user-1",
        action_type="login_success",
    )
    await repo.append(entry)
    results, count = await repo.list_by_user("user-1")
    assert count == 1


async def test_append_inserts_entry(repo: SqliteAuditLogRepository):
    """append() should insert an entry that can be retrieved."""
    entry = AuditEntry(
        id="entry-001",
        timestamp=datetime(2024, 1, 15, 10, 30, 0, tzinfo=UTC),
        actor_user_id="actor-1",
        target_user_id="target-1",
        action_type="role_changed",
        action_detail='{"old_role": "viewer", "new_role": "operator"}',
        source_ip="192.168.1.1",
    )
    await repo.append(entry)

    results, count = await repo.list_by_user("actor-1")
    assert count == 1
    assert results[0].id == "entry-001"
    assert results[0].actor_user_id == "actor-1"
    assert results[0].target_user_id == "target-1"
    assert results[0].action_type == "role_changed"
    assert results[0].action_detail == '{"old_role": "viewer", "new_role": "operator"}'
    assert results[0].source_ip == "192.168.1.1"


async def test_append_with_null_optional_fields(repo: SqliteAuditLogRepository):
    """append() should handle None for optional fields."""
    entry = AuditEntry(
        actor_user_id="actor-1",
        action_type="login_success",
        target_user_id=None,
        action_detail=None,
        source_ip=None,
    )
    await repo.append(entry)

    results, count = await repo.list_by_user("actor-1")
    assert count == 1
    assert results[0].target_user_id is None
    assert results[0].action_detail is None
    assert results[0].source_ip is None


async def test_list_by_user_matches_actor(repo: SqliteAuditLogRepository):
    """list_by_user should return entries where actor_user_id matches."""
    await repo.append(AuditEntry(actor_user_id="user-A", action_type="login_success"))
    await repo.append(AuditEntry(actor_user_id="user-B", action_type="login_success"))

    results, count = await repo.list_by_user("user-A")
    assert count == 1
    assert all(r.actor_user_id == "user-A" for r in results)


async def test_list_by_user_matches_target(repo: SqliteAuditLogRepository):
    """list_by_user should return entries where target_user_id matches."""
    await repo.append(
        AuditEntry(
            actor_user_id="admin-1",
            target_user_id="user-A",
            action_type="role_changed",
        )
    )
    await repo.append(
        AuditEntry(
            actor_user_id="admin-1",
            target_user_id="user-B",
            action_type="role_changed",
        )
    )

    results, count = await repo.list_by_user("user-A")
    assert count == 1
    assert results[0].target_user_id == "user-A"


async def test_list_by_user_matches_both_actor_and_target(repo: SqliteAuditLogRepository):
    """list_by_user should return entries where user is actor OR target."""
    # user-A as actor
    await repo.append(AuditEntry(actor_user_id="user-A", action_type="login_success"))
    # user-A as target
    await repo.append(
        AuditEntry(
            actor_user_id="admin-1",
            target_user_id="user-A",
            action_type="role_changed",
        )
    )
    # unrelated entry
    await repo.append(AuditEntry(actor_user_id="user-B", action_type="login_success"))

    results, count = await repo.list_by_user("user-A")
    assert count == 2


async def test_list_by_user_ordered_by_timestamp_desc(repo: SqliteAuditLogRepository):
    """Results should be ordered by timestamp descending (newest first)."""
    await repo.append(
        AuditEntry(
            actor_user_id="user-A",
            timestamp=datetime(2024, 1, 1, tzinfo=UTC),
            action_type="login_success",
        )
    )
    await repo.append(
        AuditEntry(
            actor_user_id="user-A",
            timestamp=datetime(2024, 1, 3, tzinfo=UTC),
            action_type="logout",
        )
    )
    await repo.append(
        AuditEntry(
            actor_user_id="user-A",
            timestamp=datetime(2024, 1, 2, tzinfo=UTC),
            action_type="password_changed",
        )
    )

    results, count = await repo.list_by_user("user-A")
    assert count == 3
    assert results[0].action_type == "logout"  # Jan 3
    assert results[1].action_type == "password_changed"  # Jan 2
    assert results[2].action_type == "login_success"  # Jan 1


async def test_list_by_user_pagination(repo: SqliteAuditLogRepository):
    """Pagination with offset and limit should work correctly."""
    for i in range(10):
        await repo.append(
            AuditEntry(
                actor_user_id="user-A",
                timestamp=datetime(2024, 1, i + 1, tzinfo=UTC),
                action_type=f"action_{i}",
            )
        )

    # First page
    results, count = await repo.list_by_user("user-A", offset=0, limit=3)
    assert count == 10
    assert len(results) == 3

    # Second page
    results, count = await repo.list_by_user("user-A", offset=3, limit=3)
    assert count == 10
    assert len(results) == 3

    # Last partial page
    results, count = await repo.list_by_user("user-A", offset=9, limit=3)
    assert count == 10
    assert len(results) == 1


async def test_list_by_user_empty_result(repo: SqliteAuditLogRepository):
    """list_by_user should return empty list and 0 count for unknown user."""
    results, count = await repo.list_by_user("nonexistent-user")
    assert count == 0
    assert results == []


async def test_sql_injection_in_user_id(repo: SqliteAuditLogRepository):
    """Parameterized queries should prevent SQL injection via user_id."""
    malicious_id = "'; DROP TABLE audit_logs; --"

    # This should not crash or drop the table
    results, count = await repo.list_by_user(malicious_id)
    assert count == 0
    assert results == []

    # Table should still work
    await repo.append(AuditEntry(actor_user_id="safe-user", action_type="login_success"))
    results, count = await repo.list_by_user("safe-user")
    assert count == 1


async def test_sql_injection_in_entry_fields(repo: SqliteAuditLogRepository):
    """Parameterized queries should prevent SQL injection via entry fields."""
    entry = AuditEntry(
        actor_user_id="'; DROP TABLE audit_logs; --",
        target_user_id='" OR 1=1 --',
        action_type="Robert'); DROP TABLE audit_logs;--",
        action_detail="1; DELETE FROM audit_logs WHERE 1=1",
        source_ip="0.0.0.0' OR '1'='1",
    )
    await repo.append(entry)

    # Table should still work and entry should be stored literally
    results, count = await repo.list_by_user("'; DROP TABLE audit_logs; --")
    assert count == 1
    assert results[0].actor_user_id == "'; DROP TABLE audit_logs; --"


async def test_initialize_is_idempotent(repo: SqliteAuditLogRepository):
    """Calling initialize() multiple times should not fail or lose data."""
    await repo.append(AuditEntry(actor_user_id="user-1", action_type="login_success"))

    # Re-initialize
    await repo.initialize()

    # Data should still be there
    results, count = await repo.list_by_user("user-1")
    assert count == 1
