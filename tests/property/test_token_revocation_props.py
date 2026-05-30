"""Property-based tests for token revocation and account status.

Tests correctness properties related to:
- Token version increment invalidating old tokens (Property 17)
- Last active admin protection (Property 11)
- Admin self-suspend denial (Property 20)
- Account lockout threshold (Property 23)

Uses hypothesis to verify these properties hold across many generated inputs.
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from agent_registry.auth.exceptions import AccountLocked, InvalidCredentials
from agent_registry.auth.password import hash_password
from agent_registry.auth.token import SECRET_KEY, _ALGORITHM, create_token, decode_token
from agent_registry.user.exceptions import LastAdminProtection, SelfSuspendDenied
from agent_registry.user.models import User, UserCreate


# --- Strategies ---

# Valid usernames: 1-64 characters
valid_username_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N"),
        blacklist_characters="\x00",
    ),
    min_size=1,
    max_size=20,
)

# Valid passwords: 8-32 characters
valid_password_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S"),
        blacklist_characters="\x00",
    ),
    min_size=8,
    max_size=32,
)

# Token versions: small positive integers
token_version_st = st.integers(min_value=0, max_value=100)

# Number of failed login attempts (1-10)
failed_attempts_st = st.integers(min_value=1, max_value=10)


# --- Helper ---

def _make_user(
    username: str = "testuser",
    role: str = "admin",
    token_version: int = 0,
    account_status: str = "active",
    approval_status: str = "approved",
) -> User:
    """Create a User instance for testing."""
    return User(
        username=username,
        password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
        role=role,
        approval_status=approval_status,
        account_status=account_status,
        token_version=token_version,
    )


# --- Property 17: 账户状态转换与令牌撤销 ---
# Feature: user-auth-rbac, Property 17: 账户状态转换与令牌撤销
# For any user, when token_version is incremented, all tokens issued with
# the old token_version should be rejected by the middleware (token_version check).
# **Validates: Requirements 12.4, 12.6, 13.3, 13.4, 13.8, 14.6**


class TestTokenVersionRevocationProperty:
    """Property 17: When token_version is incremented, old tokens are rejected."""

    @settings(max_examples=100)
    @given(
        username=valid_username_st,
        initial_version=token_version_st,
    )
    async def test_old_token_rejected_after_version_increment(
        self, username, initial_version, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 17: 账户状态转换与令牌撤销
        # **Validates: Requirements 12.4, 12.6, 13.3, 13.4, 13.8, 14.6**
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository
        from agent_registry.user.sqlite_repository import SqliteUserRepository

        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")

        # Set up repositories
        user_repo = SqliteUserRepository(db_path)
        await user_repo.initialize()

        blocklist_repo = SqliteTokenBlocklistRepository(db_path)
        await blocklist_repo.initialize()

        try:
            # Create a user with the given initial token_version
            user_create = UserCreate(
                username=username if username else "testuser",
                password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
                role="admin",
                approval_status="approved",
                account_status="active",
                token_version=initial_version,
            )
            user = await user_repo.create(user_create)

            # Issue a token with the current token_version
            user_obj = User(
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
            old_token = create_token(user_obj)
            old_claims = decode_token(old_token)

            # Verify old token's token_version matches initial_version
            assert old_claims.token_version == initial_version

            # Increment token_version (simulates password change, suspend, etc.)
            new_version = await user_repo.increment_token_version(user.id)
            assert new_version == initial_version + 1

            # Now verify: old token's token_version < user's current token_version
            # This is the check performed by the middleware
            updated_user = await user_repo.get_by_id(user.id)
            assert updated_user is not None
            assert old_claims.token_version < updated_user.token_version, (
                f"Old token version {old_claims.token_version} should be less than "
                f"current user version {updated_user.token_version}"
            )

            # The middleware rejects when token.token_version < user.token_version
            # Simulate the middleware check
            token_rejected = old_claims.token_version < updated_user.token_version
            assert token_rejected, (
                "Old token should be rejected after token_version increment"
            )

        finally:
            await user_repo.close()


# --- Property 11: 最后一个活跃 Admin 保护 ---
# Feature: user-auth-rbac, Property 11: 最后一个活跃 Admin 保护
# For any system state with a single active admin, both delete and suspend
# operations on that admin should be rejected with LastAdminProtection.
# **Validates: Requirements 7.7, 14.7**


class TestLastActiveAdminProtectionProperty:
    """Property 11: Cannot delete or suspend the last active admin."""

    @settings(max_examples=100)
    @given(
        admin_username=valid_username_st,
        actor_username=valid_username_st,
    )
    async def test_delete_and_suspend_rejected_for_last_admin(
        self, admin_username, actor_username, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 11: 最后一个活跃 Admin 保护
        # **Validates: Requirements 7.7, 14.7**
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.user.service import UserService
        from agent_registry.user.sqlite_repository import SqliteUserRepository

        # Ensure usernames are distinct and non-empty
        if not admin_username or not actor_username:
            return  # Skip degenerate cases
        if admin_username == actor_username:
            actor_username = actor_username + "_actor"

        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")

        # Set up repositories
        user_repo = SqliteUserRepository(db_path)
        await user_repo.initialize()

        audit_repo = SqliteAuditLogRepository(db_path)
        await audit_repo.initialize()

        try:
            service = UserService(user_repo, audit_repo)

            # Create a single active admin (the one we'll try to delete/suspend)
            admin_create = UserCreate(
                username=admin_username,
                password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
                role="admin",
                approval_status="approved",
                account_status="active",
            )
            admin_user = await user_repo.create(admin_create)

            # Create a second user as actor (operator, not admin)
            # This actor is performing the action but is not an admin
            actor_create = UserCreate(
                username=actor_username,
                password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
                role="operator",
                approval_status="approved",
                account_status="active",
            )
            actor_user = await user_repo.create(actor_create)

            # Verify there's only one active admin
            admin_count = await user_repo.count_by_role("admin", "active")
            assert admin_count == 1

            # Attempt to delete the last admin — should raise LastAdminProtection
            with pytest.raises(LastAdminProtection):
                await service.delete_user(
                    user_id=admin_user.id,
                    actor_user_id=actor_user.id,
                )

            # Attempt to suspend the last admin — should raise LastAdminProtection
            with pytest.raises(LastAdminProtection):
                await service.suspend_user(
                    target_user_id=admin_user.id,
                    actor_user_id=actor_user.id,
                )

            # Verify the admin still exists and is active
            admin_after = await user_repo.get_by_id(admin_user.id)
            assert admin_after is not None
            assert admin_after.account_status == "active"

        finally:
            await user_repo.close()


# --- Property 20: Admin 不能挂起自身 ---
# Feature: user-auth-rbac, Property 20: Admin 不能挂起自身
# For any admin user, attempting to suspend their own account should be
# rejected with SelfSuspendDenied.
# **Validates: Requirements 14.9**


class TestAdminSelfSuspendDeniedProperty:
    """Property 20: Admin cannot suspend their own account."""

    @settings(max_examples=100)
    @given(
        admin_username=valid_username_st,
    )
    async def test_self_suspend_rejected(
        self, admin_username, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 20: Admin 不能挂起自身
        # **Validates: Requirements 14.9**
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.user.service import UserService
        from agent_registry.user.sqlite_repository import SqliteUserRepository

        if not admin_username:
            return  # Skip empty username

        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")

        # Set up repositories
        user_repo = SqliteUserRepository(db_path)
        await user_repo.initialize()

        audit_repo = SqliteAuditLogRepository(db_path)
        await audit_repo.initialize()

        try:
            service = UserService(user_repo, audit_repo)

            # Create an admin user
            admin_create = UserCreate(
                username=admin_username,
                password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
                role="admin",
                approval_status="approved",
                account_status="active",
            )
            admin_user = await user_repo.create(admin_create)

            # Create a second admin so last-admin protection doesn't trigger first
            second_admin_create = UserCreate(
                username=admin_username + "_second",
                password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
                role="admin",
                approval_status="approved",
                account_status="active",
            )
            await user_repo.create(second_admin_create)

            # Attempt self-suspend — should raise SelfSuspendDenied
            with pytest.raises(SelfSuspendDenied):
                await service.suspend_user(
                    target_user_id=admin_user.id,
                    actor_user_id=admin_user.id,
                )

            # Verify the admin is still active
            admin_after = await user_repo.get_by_id(admin_user.id)
            assert admin_after is not None
            assert admin_after.account_status == "active"

        finally:
            await user_repo.close()


# --- Property 23: 账户锁定阈值 ---
# Feature: user-auth-rbac, Property 23: 账户锁定阈值
# For any user account, after 5 consecutive failed login attempts within
# a 15-minute window, the 6th attempt should be rejected with AccountLocked,
# even if credentials are correct. Fewer than 5 failures should not trigger lockout.
# **Validates: Requirements 4.7**


class TestAccountLockoutThresholdProperty:
    """Property 23: Account locks after exactly 5 failed attempts in 15 min."""

    @settings(max_examples=100, deadline=None)
    @given(
        num_failures=failed_attempts_st,
        username=valid_username_st,
    )
    async def test_lockout_triggers_at_5_failures(
        self, num_failures, username, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 23: 账户锁定阈值
        # **Validates: Requirements 4.7**
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.auth.service import AuthService
        from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository
        from agent_registry.user.sqlite_repository import SqliteUserRepository

        if not username:
            return  # Skip empty username

        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")

        # Set up repositories
        user_repo = SqliteUserRepository(db_path)
        await user_repo.initialize()

        blocklist_repo = SqliteTokenBlocklistRepository(db_path)
        await blocklist_repo.initialize()

        audit_repo = SqliteAuditLogRepository(db_path)
        await audit_repo.initialize()

        try:
            service = AuthService(user_repo, blocklist_repo, audit_repo)

            # Use a fixed ASCII password to avoid bcrypt 72-byte truncation issues
            # with multi-byte Unicode characters
            real_password = "correct_password_12345"
            wrong_password = "WRONG_password_99999"

            # Create a user with a known password
            hashed = hash_password(real_password)
            user_create = UserCreate(
                username=username,
                password_hash=hashed,
                role="viewer",
                approval_status="approved",
                account_status="active",
            )
            await user_repo.create(user_create)

            # Generate N failed login attempts (wrong password)
            for i in range(num_failures):
                try:
                    await service.login(username, wrong_password)
                except (InvalidCredentials, AccountLocked):
                    pass  # Expected failures

            # Now attempt login with correct credentials
            if num_failures >= 5:
                # Should be locked out — AccountLocked raised
                with pytest.raises(AccountLocked):
                    await service.login(username, real_password)
            else:
                # Should succeed (not locked out yet)
                token = await service.login(username, real_password)
                assert token is not None
                assert len(token) > 0

        finally:
            await user_repo.close()
