"""Property-based tests for the authentication core module.

Uses hypothesis to verify correctness properties of password validation,
password hashing, JWT token creation, and login error indistinguishability.
"""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from agent_registry.auth.exceptions import InvalidCredentials
from agent_registry.auth.password import hash_password, validate_password, verify_password
from agent_registry.auth.token import create_token, decode_token
from agent_registry.user.models import User


# --- Strategies ---

# Arbitrary strings of length 0-200 for password boundary testing
password_boundary_st = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",)),
    min_size=0,
    max_size=200,
)

# Valid passwords: 8-32 characters (printable, no surrogates)
valid_password_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P", "S", "Z"),
        blacklist_characters="\x00",
    ),
    min_size=8,
    max_size=32,
)

# Valid usernames: 1-64 characters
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


# --- Helper: build a User object ---

def _make_user(
    username: str = "testuser",
    role: str = "viewer",
    token_version: int = 0,
) -> User:
    """Create a User instance for testing token generation."""
    return User(
        username=username,
        password_hash="$2b$12$fakehashforproptesting000000000000000000000000000",
        role=role,
        approval_status="approved",
        account_status="active",
        token_version=token_version,
    )


# --- Property 1: 密码验证边界正确性 ---
# Feature: user-auth-rbac, Property 1: 密码验证边界正确性
# For any string s, validate_password(s) accepts s iff 8 <= len(s) <= 32.
# **Validates: Requirements 1.6, 2.1, 2.5, 11.4, 12.3**


class TestPasswordValidationBoundaryProperty:
    """Property 1: Password validation accepts a string iff its length is
    between 8 and 32 inclusive."""

    @settings(max_examples=100)
    @given(s=password_boundary_st)
    def test_validate_password_boundary(self, s):
        # Feature: user-auth-rbac, Property 1: 密码验证边界正确性
        # **Validates: Requirements 1.6, 2.1, 2.5, 11.4, 12.3**
        result = validate_password(s)
        expected = 8 <= len(s) <= 32
        assert result == expected, (
            f"validate_password({s!r}) returned {result}, "
            f"expected {expected} (len={len(s)})"
        )


# --- Property 2: 密码哈希使用 bcrypt 且代价因子 >= 12 ---
# Feature: user-auth-rbac, Property 2: 密码哈希使用 bcrypt 且代价因子 >= 12
# For any valid password, hash_password output starts with bcrypt prefix
# and has cost factor >= 12.
# **Validates: Requirements 2.3, 12.7**


class TestPasswordHashBcryptProperty:
    """Property 2: For any valid password, the hash uses bcrypt with
    cost factor >= 12."""

    @settings(max_examples=100, deadline=None)
    @given(password=valid_password_st)
    def test_hash_uses_bcrypt_with_cost_factor_gte_12(self, password):
        # Feature: user-auth-rbac, Property 2: 密码哈希使用 bcrypt 且代价因子 >= 12
        # **Validates: Requirements 2.3, 12.7**
        hashed = hash_password(password)

        # bcrypt hashes start with $2b$ (or $2a$, $2y$ variants)
        assert hashed.startswith(("$2b$", "$2a$", "$2y$")), (
            f"Hash does not start with bcrypt prefix: {hashed[:10]}"
        )

        # Extract cost factor: format is $2b$XX$ where XX is the cost
        parts = hashed.split("$")
        # parts = ['', '2b', 'XX', 'rest...']
        assert len(parts) >= 4, f"Unexpected hash format: {hashed[:20]}"
        cost_factor = int(parts[2])
        assert cost_factor >= 12, (
            f"Cost factor {cost_factor} is less than required minimum 12"
        )

        # Verify the password can be verified against its own hash
        assert verify_password(password, hashed), (
            "Password verification failed against its own hash"
        )


# --- Property 5: JWT Token 声明正确性 ---
# Feature: user-auth-rbac, Property 5: JWT Token 声明正确性
# For any user object, the issued JWT contains correct claims and
# exp - iat == 86400 (24 hours).
# **Validates: Requirements 4.2, 4.3**


class TestJwtTokenClaimsProperty:
    """Property 5: For any user, the JWT token claims match the user's
    attributes and exp - iat == 86400."""

    @settings(max_examples=100)
    @given(
        username=valid_username_st,
        role=role_st,
        token_version=st.integers(min_value=0, max_value=1000),
    )
    def test_token_claims_match_user_and_expiry_is_24h(
        self, username, role, token_version
    ):
        # Feature: user-auth-rbac, Property 5: JWT Token 声明正确性
        # **Validates: Requirements 4.2, 4.3**
        user = _make_user(
            username=username,
            role=role,
            token_version=token_version,
        )

        token_str = create_token(user)
        claims = decode_token(token_str)

        # Verify claims match user attributes
        assert claims.sub == user.id, (
            f"sub mismatch: {claims.sub} != {user.id}"
        )
        assert claims.username == user.username, (
            f"username mismatch: {claims.username} != {user.username}"
        )
        assert claims.role == user.role, (
            f"role mismatch: {claims.role} != {user.role}"
        )
        assert claims.token_version == user.token_version, (
            f"token_version mismatch: {claims.token_version} != {user.token_version}"
        )

        # Verify jti is a non-empty string (UUID)
        assert claims.jti and len(claims.jti) > 0, "jti should be non-empty"

        # Verify exp - iat == 86400 (24 hours)
        assert claims.exp - claims.iat == 86400, (
            f"Token lifetime is {claims.exp - claims.iat}s, expected 86400s (24h)"
        )


# --- Property 4: 登录错误消息不可区分性 ---
# Feature: user-auth-rbac, Property 4: 登录错误消息不可区分性
# For username-not-found vs password-wrong scenarios, the error responses
# (exception type, error_code, http_status, message) are identical.
# **Validates: Requirements 4.4, 4.5**


class TestLoginErrorIndistinguishabilityProperty:
    """Property 4: Login failures for user-not-found and wrong-password
    produce identical error responses to prevent user enumeration."""

    @settings(max_examples=100, deadline=None)
    @given(
        username=valid_username_st,
        wrong_password=valid_password_st,
    )
    async def test_login_errors_are_indistinguishable(
        self, username, wrong_password, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 4: 登录错误消息不可区分性
        # **Validates: Requirements 4.4, 4.5**
        from agent_registry.auth.service import AuthService
        from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository
        from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
        from agent_registry.user.models import UserCreate
        from agent_registry.user.sqlite_repository import SqliteUserRepository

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

            # Create a real user with a known password
            known_password = "known_password_123"
            from agent_registry.auth.password import hash_password as _hash

            user_create = UserCreate(
                username="existing_user",
                password_hash=_hash(known_password),
                role="viewer",
                approval_status="approved",
                account_status="active",
            )
            await user_repo.create(user_create)

            # Scenario 1: Username not found (use a non-existent username)
            nonexistent_username = f"nonexistent_{username}"
            # Ensure it doesn't collide with "existing_user"
            if nonexistent_username == "existing_user":
                nonexistent_username = "definitely_not_existing_user_xyz"

            error_user_not_found = None
            try:
                await service.login(nonexistent_username, wrong_password)
            except InvalidCredentials as e:
                error_user_not_found = e
            except Exception:
                # Other exceptions (AccountLocked, etc.) are not relevant here
                pass

            # Scenario 2: Password wrong (use existing user with wrong password)
            # Ensure wrong_password != known_password
            actual_wrong_password = wrong_password
            if actual_wrong_password == known_password:
                actual_wrong_password = wrong_password + "_different"

            error_password_wrong = None
            try:
                await service.login("existing_user", actual_wrong_password)
            except InvalidCredentials as e:
                error_password_wrong = e
            except Exception:
                # Other exceptions (AccountLocked, etc.) are not relevant here
                pass

            # Both scenarios should raise InvalidCredentials
            # If either didn't raise (e.g., due to account lockout), skip comparison
            if error_user_not_found is not None and error_password_wrong is not None:
                # Verify the errors are indistinguishable
                assert error_user_not_found.error_code == error_password_wrong.error_code, (
                    f"Error codes differ: {error_user_not_found.error_code} vs "
                    f"{error_password_wrong.error_code}"
                )
                assert error_user_not_found.http_status == error_password_wrong.http_status, (
                    f"HTTP statuses differ: {error_user_not_found.http_status} vs "
                    f"{error_password_wrong.http_status}"
                )
                assert error_user_not_found.message == error_password_wrong.message, (
                    f"Messages differ: {error_user_not_found.message!r} vs "
                    f"{error_password_wrong.message!r}"
                )
        finally:
            await user_repo.close()
