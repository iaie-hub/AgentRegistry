"""Unit tests for UserService.

Tests the user management business logic including create, list, get,
update_role, delete (with last-admin protection), approve, and reject.
"""

import pytest
import pytest_asyncio

from agent_registry.audit.sqlite_repository import SqliteAuditLogRepository
from agent_registry.user.exceptions import (
    LastAdminProtection,
    PasswordPolicyViolation,
    UserNotFound,
)
from agent_registry.user.models import UserCreate, UserFilter
from agent_registry.user.service import UserService
from agent_registry.user.sqlite_repository import SqliteUserRepository


@pytest_asyncio.fixture
async def user_repo(tmp_path):
    """Create and initialize a SQLite user repository."""
    db_path = str(tmp_path / "test_users.db")
    repo = SqliteUserRepository(db_path)
    await repo.initialize()
    yield repo
    await repo.close()


@pytest_asyncio.fixture
async def audit_repo(tmp_path):
    """Create and initialize a SQLite audit log repository."""
    db_path = str(tmp_path / "test_audit.db")
    repo = SqliteAuditLogRepository(db_path)
    await repo.initialize()
    return repo


@pytest_asyncio.fixture
async def service(user_repo, audit_repo):
    """Create a UserService with real repositories."""
    return UserService(user_repository=user_repo, audit_repository=audit_repo)


@pytest.mark.asyncio
async def test_create_user_success(service):
    """Creating a user with valid inputs returns UserPublic."""
    result = await service.create_user(
        username="testuser",
        password="securepass123",
        role="operator",
        actor_user_id="admin-id-1",
        source_ip="127.0.0.1",
    )

    assert result.username == "testuser"
    assert result.role == "operator"
    assert result.approval_status == "approved"
    assert result.account_status == "active"
    assert result.id is not None


@pytest.mark.asyncio
async def test_create_user_password_too_short(service):
    """Creating a user with password < 8 chars raises PasswordPolicyViolation."""
    with pytest.raises(PasswordPolicyViolation):
        await service.create_user(
            username="testuser",
            password="short",
            role="viewer",
            actor_user_id="admin-id-1",
        )


@pytest.mark.asyncio
async def test_create_user_password_too_long(service):
    """Creating a user with password > 32 chars raises PasswordPolicyViolation."""
    with pytest.raises(PasswordPolicyViolation):
        await service.create_user(
            username="testuser",
            password="x" * 129,
            role="viewer",
            actor_user_id="admin-id-1",
        )


@pytest.mark.asyncio
async def test_create_user_empty_username(service):
    """Creating a user with empty username raises PasswordPolicyViolation."""
    with pytest.raises(PasswordPolicyViolation):
        await service.create_user(
            username="",
            password="validpass1",
            role="viewer",
            actor_user_id="admin-id-1",
        )


@pytest.mark.asyncio
async def test_create_user_username_too_long(service):
    """Creating a user with username > 64 chars raises PasswordPolicyViolation."""
    with pytest.raises(PasswordPolicyViolation):
        await service.create_user(
            username="x" * 65,
            password="validpass1",
            role="viewer",
            actor_user_id="admin-id-1",
        )


@pytest.mark.asyncio
async def test_create_user_duplicate_username(service):
    """Creating a user with an existing username raises UsernameTaken."""
    from agent_registry.user.exceptions import UsernameTaken

    await service.create_user(
        username="duplicate",
        password="password123",
        role="viewer",
        actor_user_id="admin-id-1",
    )

    with pytest.raises(UsernameTaken):
        await service.create_user(
            username="duplicate",
            password="password456",
            role="operator",
            actor_user_id="admin-id-1",
        )


@pytest.mark.asyncio
async def test_list_users(service):
    """list_users returns paginated UserPublic list and total count."""
    # Create a few users
    await service.create_user("user1", "password1!", "viewer", "admin-1")
    await service.create_user("user2", "password2!", "operator", "admin-1")
    await service.create_user("user3", "password3!", "admin", "admin-1")

    users, total = await service.list_users(offset=0, limit=20)

    assert total == 3
    assert len(users) == 3
    # Verify no password_hash exposed
    for u in users:
        assert not hasattr(u, "password_hash") or "password_hash" not in u.model_fields


@pytest.mark.asyncio
async def test_list_users_with_filter(service):
    """list_users respects filter criteria."""
    await service.create_user("viewer1", "password1!", "viewer", "admin-1")
    await service.create_user("admin1", "password2!", "admin", "admin-1")

    users, total = await service.list_users(
        filter=UserFilter(role="viewer")
    )

    assert total == 1
    assert users[0].username == "viewer1"


@pytest.mark.asyncio
async def test_get_user_success(service):
    """get_user returns UserPublic for existing user."""
    created = await service.create_user("getme", "password1!", "viewer", "admin-1")

    result = await service.get_user(created.id)

    assert result.id == created.id
    assert result.username == "getme"


@pytest.mark.asyncio
async def test_get_user_not_found(service):
    """get_user raises UserNotFound for non-existent ID."""
    with pytest.raises(UserNotFound):
        await service.get_user("nonexistent-id")


@pytest.mark.asyncio
async def test_update_role(service):
    """update_role changes the user's role."""
    created = await service.create_user("roleuser", "password1!", "viewer", "admin-1")

    updated = await service.update_role(
        user_id=created.id,
        new_role="operator",
        actor_user_id="admin-1",
        source_ip="10.0.0.1",
    )

    assert updated.role == "operator"


@pytest.mark.asyncio
async def test_update_role_not_found(service):
    """update_role raises UserNotFound for non-existent user."""
    with pytest.raises(UserNotFound):
        await service.update_role(
            user_id="nonexistent",
            new_role="admin",
            actor_user_id="admin-1",
        )


@pytest.mark.asyncio
async def test_delete_user_success(service):
    """delete_user removes the user."""
    # Create an admin first (so we have at least one)
    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("todelete", "password2!", "viewer", "admin-1")

    await service.delete_user(
        user_id=target.id,
        actor_user_id=admin.id,
        source_ip="10.0.0.1",
    )

    with pytest.raises(UserNotFound):
        await service.get_user(target.id)


@pytest.mark.asyncio
async def test_delete_last_admin_protection(service):
    """delete_user raises LastAdminProtection when deleting the last active admin."""
    admin = await service.create_user("onlyadmin", "password1!", "admin", "admin-1")

    with pytest.raises(LastAdminProtection):
        await service.delete_user(
            user_id=admin.id,
            actor_user_id=admin.id,
        )


@pytest.mark.asyncio
async def test_delete_admin_allowed_when_multiple(service):
    """delete_user allows deleting an admin when another active admin exists."""
    admin1 = await service.create_user("admin1", "password1!", "admin", "admin-1")
    admin2 = await service.create_user("admin2", "password2!", "admin", "admin-1")

    # Should succeed since admin2 still exists
    await service.delete_user(user_id=admin1.id, actor_user_id=admin2.id)

    with pytest.raises(UserNotFound):
        await service.get_user(admin1.id)


@pytest.mark.asyncio
async def test_approve_user(service, user_repo):
    """approve_user changes approval_status to approved."""
    # Create a pending user directly via repo
    from agent_registry.auth.password import hash_password

    user_create = UserCreate(
        username="pending_user",
        password_hash=hash_password("password1!"),
        role="viewer",
        approval_status="pending",
    )
    user = await user_repo.create(user_create)

    result = await service.approve_user(
        user_id=user.id,
        actor_user_id="admin-1",
        source_ip="10.0.0.1",
    )

    assert result.approval_status == "approved"


@pytest.mark.asyncio
async def test_reject_user(service, user_repo):
    """reject_user changes approval_status to rejected and increments token_version."""
    from agent_registry.auth.password import hash_password

    user_create = UserCreate(
        username="reject_me",
        password_hash=hash_password("password1!"),
        role="viewer",
        approval_status="pending",
    )
    user = await user_repo.create(user_create)

    result = await service.reject_user(
        user_id=user.id,
        actor_user_id="admin-1",
        source_ip="10.0.0.1",
    )

    assert result.approval_status == "rejected"

    # Verify token_version was incremented
    raw_user = await user_repo.get_by_id(user.id)
    assert raw_user.token_version == 1


@pytest.mark.asyncio
async def test_reject_user_not_found(service):
    """reject_user raises UserNotFound for non-existent user."""
    with pytest.raises(UserNotFound):
        await service.reject_user(
            user_id="nonexistent",
            actor_user_id="admin-1",
        )


@pytest.mark.asyncio
async def test_create_user_records_audit_log(service, audit_repo):
    """create_user records an audit log entry."""
    result = await service.create_user(
        username="audited",
        password="password1!",
        role="viewer",
        actor_user_id="admin-1",
        source_ip="192.168.1.1",
    )

    entries, total = await audit_repo.list_by_user(result.id)
    assert total >= 1
    assert any(e.action_type == "user_created" for e in entries)


@pytest.mark.asyncio
async def test_delete_user_records_audit_log(service, audit_repo):
    """delete_user records an audit log entry."""
    admin = await service.create_user("admin_a", "password1!", "admin", "admin-1")
    target = await service.create_user("target_a", "password2!", "viewer", "admin-1")

    await service.delete_user(user_id=target.id, actor_user_id=admin.id)

    entries, total = await audit_repo.list_by_user(target.id)
    assert any(e.action_type == "user_deleted" for e in entries)


# ─── suspend_user / activate_user tests ───


@pytest.mark.asyncio
async def test_suspend_user_success(service, user_repo):
    """suspend_user sets account_status to suspended and increments token_version."""
    from agent_registry.auth.password import hash_password

    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("target1", "password2!", "operator", "admin-1")

    result = await service.suspend_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
        source_ip="10.0.0.1",
    )

    assert result.account_status == "suspended"

    # Verify token_version was incremented
    raw_user = await user_repo.get_by_id(target.id)
    assert raw_user.token_version == 1


@pytest.mark.asyncio
async def test_suspend_user_not_found(service):
    """suspend_user raises UserNotFound for non-existent user."""
    with pytest.raises(UserNotFound):
        await service.suspend_user(
            target_user_id="nonexistent",
            actor_user_id="admin-1",
        )


@pytest.mark.asyncio
async def test_suspend_user_self_suspend_denied(service):
    """suspend_user raises SelfSuspendDenied when admin tries to suspend themselves."""
    from agent_registry.user.exceptions import SelfSuspendDenied

    admin = await service.create_user("selfadmin", "password1!", "admin", "admin-1")

    with pytest.raises(SelfSuspendDenied):
        await service.suspend_user(
            target_user_id=admin.id,
            actor_user_id=admin.id,
        )


@pytest.mark.asyncio
async def test_suspend_last_active_admin_protection(service):
    """suspend_user raises LastAdminProtection when suspending the last active admin."""
    admin = await service.create_user("onlyadmin", "password1!", "admin", "admin-1")
    # Create a non-admin user to act as the actor (won't trigger self-suspend)
    other = await service.create_user("other", "password2!", "operator", "admin-1")

    with pytest.raises(LastAdminProtection):
        await service.suspend_user(
            target_user_id=admin.id,
            actor_user_id=other.id,
        )


@pytest.mark.asyncio
async def test_suspend_admin_allowed_when_multiple(service, user_repo):
    """suspend_user allows suspending an admin when another active admin exists."""
    admin1 = await service.create_user("admin1", "password1!", "admin", "admin-1")
    admin2 = await service.create_user("admin2", "password2!", "admin", "admin-1")

    result = await service.suspend_user(
        target_user_id=admin1.id,
        actor_user_id=admin2.id,
    )

    assert result.account_status == "suspended"


@pytest.mark.asyncio
async def test_activate_user_success(service, user_repo):
    """activate_user sets account_status to active."""
    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("target1", "password2!", "operator", "admin-1")

    # First suspend the user
    await service.suspend_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
    )

    # Then activate
    result = await service.activate_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
        source_ip="10.0.0.1",
    )

    assert result.account_status == "active"


@pytest.mark.asyncio
async def test_activate_user_not_found(service):
    """activate_user raises UserNotFound for non-existent user."""
    with pytest.raises(UserNotFound):
        await service.activate_user(
            target_user_id="nonexistent",
            actor_user_id="admin-1",
        )


@pytest.mark.asyncio
async def test_suspend_user_records_audit_log(service, audit_repo):
    """suspend_user records an audit log entry."""
    admin = await service.create_user("admin_s", "password1!", "admin", "admin-1")
    target = await service.create_user("target_s", "password2!", "viewer", "admin-1")

    await service.suspend_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
        source_ip="192.168.1.1",
    )

    entries, total = await audit_repo.list_by_user(target.id)
    assert any(e.action_type == "account_suspended" for e in entries)


@pytest.mark.asyncio
async def test_activate_user_records_audit_log(service, audit_repo):
    """activate_user records an audit log entry."""
    admin = await service.create_user("admin_a2", "password1!", "admin", "admin-1")
    target = await service.create_user("target_a2", "password2!", "viewer", "admin-1")

    # Suspend first
    await service.suspend_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
    )

    # Then activate
    await service.activate_user(
        target_user_id=target.id,
        actor_user_id=admin.id,
        source_ip="192.168.1.1",
    )

    entries, total = await audit_repo.list_by_user(target.id)
    assert any(e.action_type == "account_activated" for e in entries)


# ─── admin_reset_password tests ───


@pytest.mark.asyncio
async def test_admin_reset_password_success(service, user_repo):
    """admin_reset_password updates the password hash and increments token_version."""
    from agent_registry.auth.password import verify_password

    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("target1", "password2!", "viewer", "admin-1")

    result = await service.admin_reset_password(
        target_user_id=target.id,
        new_password="newpass789!",
        actor_user_id=admin.id,
        source_ip="10.0.0.1",
    )

    assert result.id == target.id
    assert result.username == "target1"

    # Verify the password was actually updated
    raw_user = await user_repo.get_by_id(target.id)
    assert verify_password("newpass789!", raw_user.password_hash)

    # Verify token_version was incremented
    assert raw_user.token_version == 1


@pytest.mark.asyncio
async def test_admin_reset_password_user_not_found(service):
    """admin_reset_password raises UserNotFound for non-existent user."""
    with pytest.raises(UserNotFound):
        await service.admin_reset_password(
            target_user_id="nonexistent",
            new_password="newpass789!",
            actor_user_id="admin-1",
        )


@pytest.mark.asyncio
async def test_admin_reset_password_policy_violation(service):
    """admin_reset_password raises PasswordPolicyViolation for short password."""
    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("target1", "password2!", "viewer", "admin-1")

    with pytest.raises(PasswordPolicyViolation):
        await service.admin_reset_password(
            target_user_id=target.id,
            new_password="short",
            actor_user_id=admin.id,
        )


@pytest.mark.asyncio
async def test_admin_reset_password_too_long(service):
    """admin_reset_password raises PasswordPolicyViolation for password > 32 chars."""
    admin = await service.create_user("admin1", "password1!", "admin", "admin-1")
    target = await service.create_user("target1", "password2!", "viewer", "admin-1")

    with pytest.raises(PasswordPolicyViolation):
        await service.admin_reset_password(
            target_user_id=target.id,
            new_password="x" * 129,
            actor_user_id=admin.id,
        )


@pytest.mark.asyncio
async def test_admin_reset_password_records_audit_log(service, audit_repo):
    """admin_reset_password records an audit log entry."""
    admin = await service.create_user("admin_r", "password1!", "admin", "admin-1")
    target = await service.create_user("target_r", "password2!", "viewer", "admin-1")

    await service.admin_reset_password(
        target_user_id=target.id,
        new_password="newpass789!",
        actor_user_id=admin.id,
        source_ip="192.168.1.1",
    )

    entries, total = await audit_repo.list_by_user(target.id)
    assert any(e.action_type == "password_reset" for e in entries)

    # Verify the audit entry has correct actor
    reset_entry = next(e for e in entries if e.action_type == "password_reset")
    assert reset_entry.actor_user_id == admin.id
    assert reset_entry.source_ip == "192.168.1.1"
