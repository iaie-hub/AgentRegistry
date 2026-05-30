"""Property-based tests for registration and approval flow.

Tests Properties 15, 16, and 24 from the design document, verifying:
- Registration default states vs admin-created user states
- Approval status transitions and their effect on login ability
- User list count consistency across filters
"""

import pytest
from hypothesis import given, settings, assume
from hypothesis import strategies as st

from agent_registry.auth.password import hash_password, validate_password
from agent_registry.auth.service import AuthService
from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
from agent_registry.auth.sqlite_blocklist import SqliteTokenBlocklistRepository
from agent_registry.user.exceptions import UsernameTaken
from agent_registry.user.models import UserCreate, UserFilter
from agent_registry.user.service import UserService
from agent_registry.user.sqlite_repository import SqliteUserRepository


# --- Strategies ---

# Valid usernames: 1-64 printable characters (no null bytes)
valid_username_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N"),
        blacklist_characters="\x00",
    ),
    min_size=1,
    max_size=32,
)

# Valid passwords: 8-32 characters
valid_password_st = st.text(
    alphabet=st.characters(
        whitelist_categories=("L", "N", "P"),
        blacklist_characters="\x00",
    ),
    min_size=8,
    max_size=20,
)

# Valid roles
role_st = st.sampled_from(["admin", "operator", "viewer"])

# Valid approval statuses
approval_status_st = st.sampled_from(["pending", "approved", "rejected"])


# --- Helpers ---


async def _setup_repos(tmp_path):
    """Create and initialize all repositories for testing."""
    db_path = str(tmp_path / "test.db")
    user_repo = SqliteUserRepository(db_path)
    await user_repo.initialize()
    blocklist_repo = SqliteTokenBlocklistRepository(db_path)
    await blocklist_repo.initialize()
    audit_repo = SqliteAuditLogRepository(db_path)
    await audit_repo.initialize()
    return user_repo, blocklist_repo, audit_repo


# --- Property 15: 注册用户默认状态正确性 ---
# Feature: user-auth-rbac, Property 15: 注册用户默认状态正确性
# Generate registration vs admin-creation, verify correct default states
# **Validates: Requirements 6.8, 11.2, 11.11, 14.2**


class TestRegistrationDefaultStateProperty:
    """Property 15: For any user created via self-registration, role=viewer,
    approval_status=pending, account_status=active. For any user created via
    admin create_user, approval_status=approved."""

    @settings(max_examples=100, deadline=None)
    @given(username=valid_username_st, password=valid_password_st)
    async def test_registered_user_has_correct_defaults(
        self, username, password, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 15: 注册用户默认状态正确性
        # **Validates: Requirements 6.8, 11.2, 11.11, 14.2**
        tmp_path = tmp_path_factory.mktemp("db")
        user_repo, blocklist_repo, audit_repo = await _setup_repos(tmp_path)
        try:
            auth_service = AuthService(user_repo, blocklist_repo, audit_repo)

            # Register user via self-service
            await auth_service.register(
                username=username,
                password=password,
                confirm_password=password,
            )

            # Verify the created user's default states
            user = await user_repo.get_by_username(username)
            assert user is not None
            assert user.role == "viewer"
            assert user.approval_status == "pending"
            assert user.account_status == "active"
        finally:
            await user_repo.close()

    @settings(max_examples=100, deadline=None)
    @given(
        username=valid_username_st,
        password=valid_password_st,
        role=role_st,
    )
    async def test_admin_created_user_has_approved_status(
        self, username, password, role, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 15: 注册用户默认状态正确性
        # **Validates: Requirements 6.8, 11.2, 11.11, 14.2**
        tmp_path = tmp_path_factory.mktemp("db")
        user_repo, blocklist_repo, audit_repo = await _setup_repos(tmp_path)
        try:
            user_service = UserService(user_repo, audit_repo)

            # Create user via admin action
            result = await user_service.create_user(
                username=username,
                password=password,
                role=role,
                actor_user_id="admin-actor-id",
            )

            # Verify approval_status is directly approved
            assert result.approval_status == "approved"
            assert result.account_status == "active"
            assert result.role == role
        finally:
            await user_repo.close()


# --- Property 16: 审核状态转换正确性 ---
# Feature: user-auth-rbac, Property 16: 审核状态转换正确性
# Generate pending users, apply approve/reject, verify state transitions and login ability
# **Validates: Requirements 11.8, 11.9**


class TestApprovalStateTransitionProperty:
    """Property 16: For any pending user, approve → approved (can login),
    reject → rejected (cannot login)."""

    @settings(max_examples=100, deadline=None)
    @given(username=valid_username_st, password=valid_password_st)
    async def test_approve_pending_user_enables_login(
        self, username, password, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 16: 审核状态转换正确性
        # **Validates: Requirements 11.8, 11.9**
        tmp_path = tmp_path_factory.mktemp("db")
        user_repo, blocklist_repo, audit_repo = await _setup_repos(tmp_path)
        try:
            auth_service = AuthService(user_repo, blocklist_repo, audit_repo)
            user_service = UserService(user_repo, audit_repo)

            # Register a pending user
            await auth_service.register(
                username=username,
                password=password,
                confirm_password=password,
            )

            # Verify user is pending
            user = await user_repo.get_by_username(username)
            assert user is not None
            assert user.approval_status == "pending"

            # Verify login fails while pending
            from agent_registry.auth.exceptions import AccountPending

            with pytest.raises(AccountPending):
                await auth_service.login(username=username, password=password)

            # Approve the user
            approved = await user_service.approve_user(
                user_id=user.id,
                actor_user_id="admin-actor-id",
            )
            assert approved.approval_status == "approved"

            # Verify login succeeds after approval
            token = await auth_service.login(username=username, password=password)
            assert token is not None
            assert len(token) > 0
        finally:
            await user_repo.close()

    @settings(max_examples=100, deadline=None)
    @given(username=valid_username_st, password=valid_password_st)
    async def test_reject_pending_user_prevents_login(
        self, username, password, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 16: 审核状态转换正确性
        # **Validates: Requirements 11.8, 11.9**
        tmp_path = tmp_path_factory.mktemp("db")
        user_repo, blocklist_repo, audit_repo = await _setup_repos(tmp_path)
        try:
            auth_service = AuthService(user_repo, blocklist_repo, audit_repo)
            user_service = UserService(user_repo, audit_repo)

            # Register a pending user
            await auth_service.register(
                username=username,
                password=password,
                confirm_password=password,
            )

            # Verify user is pending
            user = await user_repo.get_by_username(username)
            assert user is not None
            assert user.approval_status == "pending"

            # Reject the user
            rejected = await user_service.reject_user(
                user_id=user.id,
                actor_user_id="admin-actor-id",
            )
            assert rejected.approval_status == "rejected"

            # Verify login fails after rejection
            from agent_registry.auth.exceptions import AccountRejected

            with pytest.raises(AccountRejected):
                await auth_service.login(username=username, password=password)
        finally:
            await user_repo.close()


# --- Property 24: 用户列表计数一致性 ---
# Feature: user-auth-rbac, Property 24: 用户列表计数一致性
# Generate N users with various approval_statuses, verify count matches and filter sums equal total
# **Validates: Requirements 10.6, 11.10**


class TestUserListCountConsistencyProperty:
    """Property 24: For any N users with various approval_statuses,
    list_users total == N, and sum of filtered counts by each status == N."""

    @settings(max_examples=100, deadline=None)
    @given(
        statuses=st.lists(
            approval_status_st,
            min_size=1,
            max_size=30,
        )
    )
    async def test_total_count_matches_inserted_users(
        self, statuses, tmp_path_factory
    ):
        # Feature: user-auth-rbac, Property 24: 用户列表计数一致性
        # **Validates: Requirements 10.6, 11.10**
        tmp_path = tmp_path_factory.mktemp("db")
        user_repo, blocklist_repo, audit_repo = await _setup_repos(tmp_path)
        try:
            user_service = UserService(user_repo, audit_repo)
            n = len(statuses)

            # Insert N users with various approval_statuses
            for i, status in enumerate(statuses):
                user_create = UserCreate(
                    username=f"user_{i:04d}",
                    password_hash="$2b$12$fakehashforpropertytesting",
                    role="viewer",
                    approval_status=status,
                    account_status="active",
                )
                await user_repo.create(user_create)

            # Verify total count matches N
            _, total = await user_service.list_users(offset=0, limit=100)
            assert total == n

            # Verify filter sums equal total
            _, pending_count = await user_service.list_users(
                offset=0, limit=100,
                filter=UserFilter(approval_status="pending"),
            )
            _, approved_count = await user_service.list_users(
                offset=0, limit=100,
                filter=UserFilter(approval_status="approved"),
            )
            _, rejected_count = await user_service.list_users(
                offset=0, limit=100,
                filter=UserFilter(approval_status="rejected"),
            )

            assert pending_count + approved_count + rejected_count == n

            # Also verify each filtered count matches expected
            expected_pending = statuses.count("pending")
            expected_approved = statuses.count("approved")
            expected_rejected = statuses.count("rejected")

            assert pending_count == expected_pending
            assert approved_count == expected_approved
            assert rejected_count == expected_rejected
        finally:
            await user_repo.close()
