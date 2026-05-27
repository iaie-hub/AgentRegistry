"""Unit tests for AuthService (login, register, init, logout).

Tests cover the core authentication flows including:
- System initialization (first admin creation)
- Login with various success/failure scenarios
- Registration with pending approval
- Logout with token blocklisting
- Account lockout after failed attempts
- Generic error messages preventing user enumeration
"""

import asyncio
import tempfile
from pathlib import Path

import pytest

from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
from agent_registry.auth.exceptions import (
    AccountLocked,
    AccountPending,
    AccountRejected,
    AccountSuspended,
    InvalidCredentials,
)
from agent_registry.auth.models import TokenClaims
from agent_registry.auth.service import AuthService
from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository
from agent_registry.auth.token import decode_token
from agent_registry.user.exceptions import (
    InitAlreadyDone,
    PasswordMismatch,
    PasswordPolicyViolation,
    UsernameTaken,
)
from agent_registry.user.models import UserCreate, UserUpdate
from agent_registry.user.sqlite_repository import SqliteUserRepository


@pytest.fixture
async def db_path(tmp_path):
    """Provide a temporary database path."""
    return str(tmp_path / "test.db")


@pytest.fixture
async def repos(db_path):
    """Set up all repositories with initialized tables."""
    user_repo = SqliteUserRepository(db_path)
    await user_repo.initialize()

    blocklist_repo = SqliteTokenBlocklistRepository(db_path)
    await blocklist_repo.initialize()

    audit_repo = SqliteAuditLogRepository(db_path)
    await audit_repo.initialize()

    yield user_repo, blocklist_repo, audit_repo

    await user_repo.close()


@pytest.fixture
async def auth_service(repos):
    """Create an AuthService with all repositories."""
    user_repo, blocklist_repo, audit_repo = repos
    return AuthService(user_repo, blocklist_repo, audit_repo)


@pytest.fixture
async def user_repo(repos):
    """Expose user repository for direct manipulation in tests."""
    return repos[0]


@pytest.fixture
async def blocklist_repo(repos):
    """Expose blocklist repository for verification in tests."""
    return repos[1]


class TestCheckInitStatus:
    """Tests for check_init_status()."""

    async def test_returns_false_when_no_users(self, auth_service):
        result = await auth_service.check_init_status()
        assert result is False

    async def test_returns_true_when_users_exist(self, auth_service, user_repo):
        from agent_registry.auth.password import hash_password

        await user_repo.create(
            UserCreate(
                username="someone",
                password_hash=hash_password("password123"),
                role="admin",
            )
        )
        result = await auth_service.check_init_status()
        assert result is True


class TestInitializeAdmin:
    """Tests for initialize_admin()."""

    async def test_creates_admin_and_returns_jwt(self, auth_service):
        token = await auth_service.initialize_admin("securepass1", "securepass1")
        assert isinstance(token, str)

        claims = decode_token(token)
        assert claims.username == "admin"
        assert claims.role == "admin"

    async def test_admin_has_approved_status(self, auth_service, user_repo):
        await auth_service.initialize_admin("securepass1", "securepass1")
        user = await user_repo.get_by_username("admin")
        assert user is not None
        assert user.approval_status == "approved"
        assert user.account_status == "active"
        assert user.role == "admin"

    async def test_rejects_if_already_initialized(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")
        with pytest.raises(InitAlreadyDone):
            await auth_service.initialize_admin("anotherpass1", "anotherpass1")

    async def test_rejects_short_password(self, auth_service):
        with pytest.raises(PasswordPolicyViolation):
            await auth_service.initialize_admin("short", "short")

    async def test_rejects_password_mismatch(self, auth_service):
        with pytest.raises(PasswordMismatch):
            await auth_service.initialize_admin("securepass1", "differentpass")


class TestLogin:
    """Tests for login()."""

    async def test_successful_login(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")
        token = await auth_service.login("admin", "securepass1")
        assert isinstance(token, str)

        claims = decode_token(token)
        assert claims.username == "admin"
        assert claims.role == "admin"

    async def test_empty_username_raises_invalid_credentials(self, auth_service):
        with pytest.raises(InvalidCredentials):
            await auth_service.login("", "somepassword")

    async def test_empty_password_raises_invalid_credentials(self, auth_service):
        with pytest.raises(InvalidCredentials):
            await auth_service.login("admin", "")

    async def test_wrong_username_raises_invalid_credentials(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")
        with pytest.raises(InvalidCredentials):
            await auth_service.login("nonexistent", "securepass1")

    async def test_wrong_password_raises_invalid_credentials(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")
        with pytest.raises(InvalidCredentials):
            await auth_service.login("admin", "wrongpassword")

    async def test_same_error_for_wrong_username_and_wrong_password(
        self, auth_service
    ):
        """Verify user enumeration prevention: same exception type for both cases."""
        await auth_service.initialize_admin("securepass1", "securepass1")

        with pytest.raises(InvalidCredentials) as exc1:
            await auth_service.login("nonexistent", "securepass1")

        with pytest.raises(InvalidCredentials) as exc2:
            await auth_service.login("admin", "wrongpassword")

        # Same error code and message
        assert exc1.value.error_code == exc2.value.error_code
        assert exc1.value.message == exc2.value.message

    async def test_pending_user_cannot_login(self, auth_service, user_repo):
        from agent_registry.auth.password import hash_password

        await user_repo.create(
            UserCreate(
                username="pending_user",
                password_hash=hash_password("validpass1"),
                role="viewer",
                approval_status="pending",
            )
        )
        with pytest.raises(AccountPending):
            await auth_service.login("pending_user", "validpass1")

    async def test_rejected_user_cannot_login(self, auth_service, user_repo):
        from agent_registry.auth.password import hash_password

        await user_repo.create(
            UserCreate(
                username="rejected_user",
                password_hash=hash_password("validpass1"),
                role="viewer",
                approval_status="rejected",
            )
        )
        with pytest.raises(AccountRejected):
            await auth_service.login("rejected_user", "validpass1")

    async def test_suspended_user_cannot_login(self, auth_service, user_repo):
        from agent_registry.auth.password import hash_password

        await user_repo.create(
            UserCreate(
                username="suspended_user",
                password_hash=hash_password("validpass1"),
                role="viewer",
                approval_status="approved",
                account_status="suspended",
            )
        )
        with pytest.raises(AccountSuspended):
            await auth_service.login("suspended_user", "validpass1")

    async def test_account_lockout_after_5_failures(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")

        # 5 failed attempts
        for _ in range(5):
            with pytest.raises(InvalidCredentials):
                await auth_service.login("admin", "wrongpassword")

        # 6th attempt should be locked
        with pytest.raises(AccountLocked):
            await auth_service.login("admin", "securepass1")

    async def test_lockout_applies_even_with_correct_password(self, auth_service):
        await auth_service.initialize_admin("securepass1", "securepass1")

        # 5 failed attempts
        for _ in range(5):
            with pytest.raises(InvalidCredentials):
                await auth_service.login("admin", "wrongpassword")

        # Correct password should still be locked
        with pytest.raises(AccountLocked):
            await auth_service.login("admin", "securepass1")


class TestRegister:
    """Tests for register()."""

    async def test_successful_registration(self, auth_service, user_repo):
        await auth_service.register("newuser", "password123", "password123")

        user = await user_repo.get_by_username("newuser")
        assert user is not None
        assert user.role == "viewer"
        assert user.approval_status == "pending"
        assert user.account_status == "active"

    async def test_rejects_short_password(self, auth_service):
        with pytest.raises(PasswordPolicyViolation):
            await auth_service.register("newuser", "short", "short")

    async def test_rejects_password_mismatch(self, auth_service):
        with pytest.raises(PasswordMismatch):
            await auth_service.register("newuser", "password123", "different123")

    async def test_rejects_duplicate_username(self, auth_service):
        await auth_service.register("newuser", "password123", "password123")
        with pytest.raises(UsernameTaken):
            await auth_service.register("newuser", "password456", "password456")

    async def test_rejects_empty_username(self, auth_service):
        with pytest.raises(PasswordPolicyViolation):
            await auth_service.register("", "password123", "password123")

    async def test_rejects_username_too_long(self, auth_service):
        with pytest.raises(PasswordPolicyViolation):
            await auth_service.register("a" * 65, "password123", "password123")


class TestLogout:
    """Tests for logout()."""

    async def test_logout_adds_jti_to_blocklist(
        self, auth_service, blocklist_repo
    ):
        token = await auth_service.initialize_admin("securepass1", "securepass1")
        claims = decode_token(token)

        await auth_service.logout(claims)

        # Verify jti is in blocklist
        assert await blocklist_repo.exists(claims.jti) is True

    async def test_logout_records_audit_log(self, auth_service, repos):
        _, _, audit_repo = repos
        token = await auth_service.initialize_admin("securepass1", "securepass1")
        claims = decode_token(token)

        await auth_service.logout(claims)

        # Check audit log has logout entry
        entries, total = await audit_repo.list_by_user(claims.sub)
        action_types = [e.action_type for e in entries]
        assert "logout" in action_types


# ─── change_password tests ───


class TestChangePassword:
    """Tests for AuthService.change_password."""

    @pytest.mark.asyncio
    async def test_change_password_success(self, auth_service, user_repo, repos):
        """Successful password change updates hash and increments token_version."""
        # Initialize admin
        token = await auth_service.initialize_admin("oldpass123", "oldpass123")
        claims = decode_token(token)
        user_id = claims.sub

        # Change password
        await auth_service.change_password(
            user_id=user_id,
            current_password="oldpass123",
            new_password="newpass456",
            confirm_new_password="newpass456",
        )

        # Verify new password works for login
        new_token = await auth_service.login("admin", "newpass456")
        assert new_token is not None

        # Verify old password no longer works
        from agent_registry.auth.exceptions import InvalidCredentials

        with pytest.raises(InvalidCredentials):
            await auth_service.login("admin", "oldpass123")

    @pytest.mark.asyncio
    async def test_change_password_wrong_current(self, auth_service, user_repo):
        """Raises CurrentPasswordWrong when current password is incorrect."""
        from agent_registry.user.exceptions import CurrentPasswordWrong

        token = await auth_service.initialize_admin("correctpass1", "correctpass1")
        claims = decode_token(token)

        with pytest.raises(CurrentPasswordWrong):
            await auth_service.change_password(
                user_id=claims.sub,
                current_password="wrongpassword",
                new_password="newpass456",
                confirm_new_password="newpass456",
            )

    @pytest.mark.asyncio
    async def test_change_password_policy_violation(self, auth_service, user_repo):
        """Raises PasswordPolicyViolation when new password is too short."""
        token = await auth_service.initialize_admin("validpass1", "validpass1")
        claims = decode_token(token)

        with pytest.raises(PasswordPolicyViolation):
            await auth_service.change_password(
                user_id=claims.sub,
                current_password="validpass1",
                new_password="short",
                confirm_new_password="short",
            )

    @pytest.mark.asyncio
    async def test_change_password_mismatch(self, auth_service, user_repo):
        """Raises PasswordMismatch when new password and confirm don't match."""
        token = await auth_service.initialize_admin("validpass1", "validpass1")
        claims = decode_token(token)

        with pytest.raises(PasswordMismatch):
            await auth_service.change_password(
                user_id=claims.sub,
                current_password="validpass1",
                new_password="newpass456",
                confirm_new_password="different1",
            )

    @pytest.mark.asyncio
    async def test_change_password_increments_token_version(
        self, auth_service, user_repo
    ):
        """Password change increments token_version to invalidate old tokens."""
        token = await auth_service.initialize_admin("oldpass123", "oldpass123")
        claims = decode_token(token)
        user_id = claims.sub

        # Get initial token_version
        user_before = await user_repo.get_by_id(user_id)
        assert user_before is not None
        version_before = user_before.token_version

        # Change password
        await auth_service.change_password(
            user_id=user_id,
            current_password="oldpass123",
            new_password="newpass456",
            confirm_new_password="newpass456",
        )

        # Verify token_version incremented
        user_after = await user_repo.get_by_id(user_id)
        assert user_after is not None
        assert user_after.token_version == version_before + 1

    @pytest.mark.asyncio
    async def test_change_password_records_audit_log(self, auth_service, repos):
        """Password change records an audit log entry."""
        _, _, audit_repo = repos
        token = await auth_service.initialize_admin("oldpass123", "oldpass123")
        claims = decode_token(token)

        await auth_service.change_password(
            user_id=claims.sub,
            current_password="oldpass123",
            new_password="newpass456",
            confirm_new_password="newpass456",
            source_ip="127.0.0.1",
        )

        entries, total = await audit_repo.list_by_user(claims.sub)
        action_types = [e.action_type for e in entries]
        assert "password_changed" in action_types

        # Verify the audit entry has source_ip
        password_entry = next(
            e for e in entries if e.action_type == "password_changed"
        )
        assert password_entry.source_ip == "127.0.0.1"
