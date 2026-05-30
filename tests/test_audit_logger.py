"""Unit tests for AuditLogger service.

Validates:
- AuditLogger.log() creates AuditEntry with correct fields and appends to repository
- ActionType enum contains all required action types
- AuditLogger works with the SqliteAuditLogRepository
"""

import tempfile

import pytest

from agent_registry.audit.logger import ActionType, AuditLogger
from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository


@pytest.fixture
async def audit_repo():
    """Create a temporary SQLite audit log repository."""
    with tempfile.NamedTemporaryFile(suffix=".db") as f:
        repository = SqliteAuditLogRepository(f.name)
        await repository.initialize()
        yield repository


@pytest.fixture
async def logger(audit_repo: SqliteAuditLogRepository):
    """Create an AuditLogger backed by the test repository."""
    return AuditLogger(audit_repo)


class TestActionTypeEnum:
    """Tests for the ActionType enum definition."""

    def test_contains_all_required_action_types(self):
        """ActionType enum should define all 13 required action types."""
        expected = {
            "login_success",
            "login_failed",
            "account_locked",
            "logout",
            "user_created",
            "user_deleted",
            "role_changed",
            "user_approved",
            "user_rejected",
            "password_changed",
            "password_reset",
            "account_suspended",
            "account_activated",
        }
        actual = {member.value for member in ActionType}
        assert actual == expected

    def test_action_type_is_str_enum(self):
        """ActionType values should be usable as plain strings."""
        assert ActionType.LOGIN_SUCCESS == "login_success"
        assert str(ActionType.ROLE_CHANGED) == "role_changed"

    def test_action_type_count(self):
        """There should be exactly 13 action types."""
        assert len(ActionType) == 13


class TestAuditLogger:
    """Tests for the AuditLogger.log() method."""

    async def test_log_creates_entry_with_all_fields(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """log() should create an AuditEntry with all provided fields."""
        await logger.log(
            actor_user_id="actor-123",
            target_user_id="target-456",
            action_type=ActionType.ROLE_CHANGED,
            action_detail="Role changed to 'operator'",
            source_ip="10.0.0.1",
        )

        results, count = await audit_repo.list_by_user("actor-123")
        assert count == 1
        entry = results[0]
        assert entry.actor_user_id == "actor-123"
        assert entry.target_user_id == "target-456"
        assert entry.action_type == "role_changed"
        assert entry.action_detail == "Role changed to 'operator'"
        assert entry.source_ip == "10.0.0.1"

    async def test_log_with_minimal_fields(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """log() should work with only required fields (actor_user_id, action_type)."""
        await logger.log(
            actor_user_id="user-1",
            action_type=ActionType.LOGIN_SUCCESS,
        )

        results, count = await audit_repo.list_by_user("user-1")
        assert count == 1
        entry = results[0]
        assert entry.actor_user_id == "user-1"
        assert entry.target_user_id is None
        assert entry.action_type == "login_success"
        assert entry.action_detail is None
        assert entry.source_ip is None

    async def test_log_generates_unique_ids(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """Each log() call should generate a unique entry ID."""
        await logger.log(actor_user_id="user-1", action_type=ActionType.LOGIN_SUCCESS)
        await logger.log(actor_user_id="user-1", action_type=ActionType.LOGOUT)

        results, count = await audit_repo.list_by_user("user-1")
        assert count == 2
        assert results[0].id != results[1].id

    async def test_log_generates_timestamp(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """Each log() call should auto-generate a timestamp."""
        await logger.log(actor_user_id="user-1", action_type=ActionType.LOGIN_SUCCESS)

        results, _ = await audit_repo.list_by_user("user-1")
        assert results[0].timestamp is not None

    async def test_log_with_string_action_type(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """log() should accept plain string action_type for backward compatibility."""
        await logger.log(
            actor_user_id="user-1",
            action_type="login_success",
        )

        results, count = await audit_repo.list_by_user("user-1")
        assert count == 1
        assert results[0].action_type == "login_success"

    async def test_log_multiple_entries(
        self, logger: AuditLogger, audit_repo: SqliteAuditLogRepository
    ):
        """Multiple log() calls should all be persisted."""
        await logger.log(
            actor_user_id="admin-1",
            target_user_id="user-2",
            action_type=ActionType.USER_CREATED,
            action_detail="Created user 'bob'",
        )
        await logger.log(
            actor_user_id="admin-1",
            target_user_id="user-2",
            action_type=ActionType.USER_APPROVED,
            action_detail="Approved user 'bob'",
        )
        await logger.log(
            actor_user_id="user-2",
            action_type=ActionType.LOGIN_SUCCESS,
            source_ip="192.168.1.100",
        )

        # Check from admin's perspective
        results, count = await audit_repo.list_by_user("admin-1")
        assert count == 2

        # Check from user's perspective (as actor and target)
        results, count = await audit_repo.list_by_user("user-2")
        assert count == 3
