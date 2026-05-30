"""Property-based tests for login and token lifecycle.

Tests correctness properties related to:
- Login credential verification correctness (Property 3)
- JWT signature verification integrity (Property 6)
- Single logout blocklist effectiveness (Property 19)
- Token blocklist TTL cleanup (Property 18)

Uses hypothesis to verify these properties hold across many generated inputs.
"""

import random
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from agent_registry.auth.exceptions import (
    AccountPending,
    AccountRejected,
    AccountSuspended,
    InvalidCredentials,
    TokenExpired,
    TokenInvalid,
)
from agent_registry.auth.password import hash_password
from agent_registry.auth.token import SECRET_KEY, _ALGORITHM, create_token, decode_token
from agent_registry.user.models import User, UserCreate


# --- Strategies ---

# Valid usernames: 1-64 characters (letters and digits only for simplicity)
valid_username_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N"),
        blacklist_characters="\x00",
    ),
    min_size=1,
    max_size=20,
)

# Valid passwords: 8-32 characters (kept short for bcrypt performance)
valid_password_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S"),
        blacklist_characters="\x00",
    ),
    min_size=8,
    max_size=32,
)

# Approval statuses
approval_status_st = st.sampled_from(["pending", "approved", "rejected"])

# Account statuses
account_status_st = st.sampled_from(["active", "suspended"])

# Roles
role_st = st.sampled_from(["admin", "operator", "viewer"])

# Boolean for correct/wrong password
correct_password_st = st.booleans()

# Byte positions for token tampering
byte_position_st = st.integers(min_value=0, max_value=500)

# Random byte values for tampering
byte_value_st = st.integers(min_value=0, max_value=255)


# --- Property 3: 登录凭据验证正确性 ---
# Feature: user-auth-rbac, Property 3: 登录凭据验证正确性
# For any user record with various approval/account statuses and passwords,
# login succeeds ONLY when password is correct AND approval_status=approved
# AND account_status=active.
# **Validates: Requirements 4.1, 11.5, 11.6, 14.5**


class TestLoginCredentialVerificationProperty:
    """Property 3: Login succeeds only when password correct AND
    approval_status=approved AND account_status=active."""

    @settings(max_examples=100, deadline=None)
    @given(
        username=valid_username_st,
        password=valid_password_st,
        approval_status=approval_status_st,
        account_status=account_status_st,
        use_correct_password=correct_password_st,
    )
    async def test_login_succeeds_only_when_all_conditions_met(
        self,
        username,
        password,
        approval_status,
        account_status,
        use_correct_password,
        tmp_path_factory,
    ):
        # Feature: user-auth-rbac, Property 3: 登录凭据验证正确性
        # **Validates: Requirements 4.1, 11.5, 11.6, 14.5**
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

            # Create user with the given statuses
            hashed = hash_password(password)
            user_create = UserCreate(
                username=username,
                password_hash=hashed,
                role="viewer",
                approval_status=approval_status,
                account_status=account_status,
            )
            await user_repo.create(user_create)

            # Determine the password to use for login attempt
            if use_correct_password:
                attempt_password = password
            else:
                attempt_password = password + "_wrong"

            # Determine expected outcome
            should_succeed = (
                use_correct_password
                and approval_status == "approved"
                and account_status == "active"
            )

            # Attempt login
            if should_succeed:
                token = await service.login(username, attempt_password)
                assert token is not None
                assert len(token) > 0
            else:
                # Should fail with one of the expected exceptions
                with pytest.raises(
                    (
                        InvalidCredentials,
                        AccountPending,
                        AccountRejected,
                        AccountSuspended,
                    )
                ):
                    await service.login(username, attempt_password)

                # Verify the specific exception type matches the failure reason
                try:
                    await service.login(username, attempt_password)
                except InvalidCredentials:
                    # Expected when password is wrong or user not found
                    assert not use_correct_password
                except AccountPending:
                    # Expected when approval_status is pending and password correct
                    assert use_correct_password and approval_status == "pending"
                except AccountRejected:
                    # Expected when approval_status is rejected and password correct
                    assert use_correct_password and approval_status == "rejected"
                except AccountSuspended:
                    # Expected when account_status is suspended and password correct
                    # and approval_status is approved
                    assert (
                        use_correct_password
                        and approval_status == "approved"
                        and account_status == "suspended"
                    )

        finally:
            await user_repo.close()


# --- Property 6: JWT 签名验证完整性 ---
# Feature: user-auth-rbac, Property 6: JWT 签名验证完整性
# For any valid JWT token, tampering with any byte in the token string
# should cause decode_token to raise TokenInvalid or TokenExpired.
# **Validates: Requirements 5.2, 13.6**


class TestJwtSignatureIntegrityProperty:
    """Property 6: Any byte tampering in a JWT token causes verification failure."""

    @settings(max_examples=100)
    @given(
        username=valid_username_st,
        role=role_st,
        tamper_position=byte_position_st,
        tamper_value=byte_value_st,
    )
    def test_tampered_token_always_rejected(
        self, username, role, tamper_position, tamper_value
    ):
        # Feature: user-auth-rbac, Property 6: JWT 签名验证完整性
        # **Validates: Requirements 5.2, 13.6**
        if not username:
            return  # Skip empty username

        # Create a valid user and token
        user = User(
            username=username,
            password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
            role=role,
            approval_status="approved",
            account_status="active",
            token_version=0,
        )
        token = create_token(user)

        # Verify the original token is valid
        claims = decode_token(token)
        assert claims.sub == user.id

        # Tamper with the token at a random position
        token_bytes = bytearray(token.encode("utf-8"))
        if len(token_bytes) == 0:
            return  # Skip if token is somehow empty

        # Clamp position to valid range
        pos = tamper_position % len(token_bytes)

        # Ensure we actually change the byte
        original_byte = token_bytes[pos]
        new_byte = tamper_value % 256
        if new_byte == original_byte:
            new_byte = (original_byte + 1) % 256

        token_bytes[pos] = new_byte

        # Try to decode the tampered bytes as a string
        try:
            tampered_token = token_bytes.decode("utf-8")
        except UnicodeDecodeError:
            # If the tampered bytes aren't valid UTF-8, the token is definitely invalid
            return

        # If the tampered token is identical to the original (shouldn't happen
        # given we changed a byte, but guard against encoding edge cases)
        if tampered_token == token:
            return

        # The tampered token should be rejected
        with pytest.raises((TokenInvalid, TokenExpired)):
            decode_token(tampered_token)


# --- Property 19: 单次登出 Blocklist 有效性 ---
# Feature: user-auth-rbac, Property 19: 单次登出 Blocklist 有效性
# For any logout operation, the current token's jti is added to the blocklist.
# After logout, the old jti is blocked, but a new token (different jti) works.
# **Validates: Requirements 13.2, 5.4**


class TestLogoutBlocklistEffectivenessProperty:
    """Property 19: After logout, old jti is blocked but new tokens work."""

    @settings(max_examples=100, deadline=None)
    @given(
        username=valid_username_st,
        password=valid_password_st,
    )
    async def test_logout_blocks_old_jti_but_new_token_works(
        self, username, password, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 19: 单次登出 Blocklist 有效性
        # **Validates: Requirements 13.2, 5.4**
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.auth.models import TokenClaims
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

            # Create a user and login to get a token
            hashed = hash_password(password)
            user_create = UserCreate(
                username=username,
                password_hash=hashed,
                role="viewer",
                approval_status="approved",
                account_status="active",
            )
            await user_repo.create(user_create)

            # Login to get first token
            token1 = await service.login(username, password)
            claims1 = decode_token(token1)

            # Logout — adds jti to blocklist
            await service.logout(claims1)

            # Verify old jti is now in the blocklist
            is_blocked = await blocklist_repo.exists(claims1.jti)
            assert is_blocked, (
                f"After logout, jti {claims1.jti} should be in the blocklist"
            )

            # Login again to get a new token with a different jti
            token2 = await service.login(username, password)
            claims2 = decode_token(token2)

            # Verify the new token has a different jti
            assert claims1.jti != claims2.jti, (
                "New token should have a different jti than the old one"
            )

            # Verify the new jti is NOT in the blocklist
            is_new_blocked = await blocklist_repo.exists(claims2.jti)
            assert not is_new_blocked, (
                f"New token jti {claims2.jti} should NOT be in the blocklist"
            )

        finally:
            await user_repo.close()


# --- Property 18: Token Blocklist TTL 清理 ---
# Feature: user-auth-rbac, Property 18: Token Blocklist TTL 清理
# For any blocklist entries, cleanup_expired removes only entries whose
# original JWT expiration time has passed. Unexpired entries are preserved.
# **Validates: Requirements 13.7**


class TestTokenBlocklistTtlCleanupProperty:
    """Property 18: cleanup_expired removes only past-expiry entries."""

    @settings(max_examples=100, deadline=None)
    @given(
        num_expired=st.integers(min_value=0, max_value=10),
        num_unexpired=st.integers(min_value=0, max_value=10),
    )
    async def test_cleanup_removes_only_expired_entries(
        self, num_expired, num_unexpired, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 18: Token Blocklist TTL 清理
        # **Validates: Requirements 13.7**
        from uuid import uuid4

        from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository

        tmp_path = tmp_path_factory.mktemp("db")
        db_path = str(tmp_path / "test.db")

        blocklist_repo = SqliteTokenBlocklistRepository(db_path)
        await blocklist_repo.initialize()

        now = datetime.now(UTC)

        # Add expired entries (expires_at in the past)
        expired_jtis = []
        for i in range(num_expired):
            jti = f"expired_{uuid4()}"
            expires_at = now - timedelta(hours=i + 1)  # 1-N hours ago
            await blocklist_repo.add(jti, expires_at)
            expired_jtis.append(jti)

        # Add unexpired entries (expires_at in the future)
        unexpired_jtis = []
        for i in range(num_unexpired):
            jti = f"unexpired_{uuid4()}"
            expires_at = now + timedelta(hours=i + 1)  # 1-N hours from now
            await blocklist_repo.add(jti, expires_at)
            unexpired_jtis.append(jti)

        # Run cleanup
        removed_count = await blocklist_repo.cleanup_expired()

        # Verify the correct number of entries were removed
        assert removed_count == num_expired, (
            f"Expected {num_expired} entries removed, got {removed_count}"
        )

        # Verify expired entries are gone
        for jti in expired_jtis:
            exists = await blocklist_repo.exists(jti)
            assert not exists, (
                f"Expired entry {jti} should have been removed by cleanup"
            )

        # Verify unexpired entries are still present
        for jti in unexpired_jtis:
            exists = await blocklist_repo.exists(jti)
            assert exists, (
                f"Unexpired entry {jti} should still be in the blocklist"
            )
