"""User management service.

Implements business logic for user CRUD operations, role management,
approval workflows, account status management, and last-admin protection.
All mutations record audit log entries for traceability.
"""

from typing import Optional

from agent_registry.audit.models import AuditEntry
from agent_registry.audit.repository import AuditLogRepository
from agent_registry.auth.password import hash_password, validate_password
from agent_registry.user.exceptions import (
    AdminDeleteDenied,
    LastAdminProtection,
    PasswordPolicyViolation,
    SelfSuspendDenied,
    UsernameTaken,
    UserNotFound,
)
from agent_registry.user.models import (
    UserCreate,
    UserFilter,
    UserPublic,
    UserUpdate,
)
from agent_registry.user.repository import UserRepository


class UserService:
    """User management business logic.

    Accepts UserRepository and AuditLogRepository via constructor injection.
    """

    def __init__(
        self,
        user_repository: UserRepository,
        audit_repository: AuditLogRepository,
    ) -> None:
        self._user_repo = user_repository
        self._audit_repo = audit_repository

    def _to_public(self, user) -> UserPublic:
        """Convert a User model to UserPublic (strips password_hash)."""
        return UserPublic(
            id=user.id,
            username=user.username,
            role=user.role,
            approval_status=user.approval_status,
            account_status=user.account_status,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )

    async def create_user(
        self,
        username: str,
        password: str,
        role: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Create a new user account (admin-initiated).

        Validates username length (1-64), password length (8-32),
        hashes the password, sets approval_status=approved, and records
        an audit log entry.

        Args:
            username: Desired username (1-64 characters).
            password: Plaintext password (8-32 characters).
            role: One of 'admin', 'operator', 'viewer'.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            UserPublic with the created user's details.

        Raises:
            PasswordPolicyViolation: If password length is not 8-32.
            UsernameTaken: If username already exists.
        """
        # Validate username length
        if not username or len(username) < 1 or len(username) > 64:
            raise PasswordPolicyViolation("Username must be between 1 and 64 characters")

        # Validate password
        if not validate_password(password):
            raise PasswordPolicyViolation(
                "Password must be between 8 and 32 characters"
            )

        # Hash password
        password_hash = hash_password(password)

        # Create user with approval_status=approved (admin-created)
        user_create = UserCreate(
            username=username,
            password_hash=password_hash,
            role=role,
            approval_status="approved",
            account_status="active",
        )

        user = await self._user_repo.create(user_create)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=user.id,
                action_type="user_created",
                action_detail=f"Created user '{username}' with role '{role}'",
                source_ip=source_ip,
            )
        )

        return self._to_public(user)

    async def list_users(
        self,
        offset: int = 0,
        limit: int = 20,
        filter: Optional[UserFilter] = None,
    ) -> tuple[list[UserPublic], int]:
        """Return a paginated list of users without password_hash.

        Args:
            offset: Number of records to skip (default 0).
            limit: Maximum records to return (default 20, max 100).
            filter: Optional filter criteria.

        Returns:
            Tuple of (list of UserPublic, total count).
        """
        users, total = await self._user_repo.list(
            offset=offset, limit=limit, filter=filter
        )
        return [self._to_public(u) for u in users], total

    async def get_user(self, user_id: str) -> UserPublic:
        """Return user details without password_hash.

        Args:
            user_id: The user's unique ID.

        Returns:
            UserPublic with the user's details.

        Raises:
            UserNotFound: If the user does not exist.
        """
        user = await self._user_repo.get_by_id(user_id)
        if user is None:
            raise UserNotFound()
        return self._to_public(user)

    async def update_role(
        self,
        user_id: str,
        new_role: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Update a user's role.

        Args:
            user_id: Target user ID.
            new_role: New role ('admin', 'operator', or 'viewer').
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            UserNotFound: If the user does not exist.
        """
        update_data = UserUpdate(role=new_role)
        user = await self._user_repo.update(user_id, update_data)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=user_id,
                action_type="role_changed",
                action_detail=f"Role changed to '{new_role}'",
                source_ip=source_ip,
            )
        )

        return self._to_public(user)

    async def delete_user(
        self,
        user_id: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> None:
        """Delete a user account.

        Checks last-admin protection before deletion. If the target user
        is an active admin and is the last one, the deletion is rejected.
        Increments token_version before deletion to invalidate all tokens.

        Args:
            user_id: Target user ID.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Raises:
            UserNotFound: If the user does not exist.
            LastAdminProtection: If deleting would leave no active admin.
        """
        # Get the user to check their role and status
        user = await self._user_repo.get_by_id(user_id)
        if user is None:
            raise UserNotFound()

        # Admin accounts cannot be deleted
        if user.role == "admin":
            raise AdminDeleteDenied()

        # Increment token_version to invalidate all existing tokens
        await self._user_repo.increment_token_version(user_id)

        # Delete the user
        await self._user_repo.delete(user_id)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=user_id,
                action_type="user_deleted",
                action_detail=f"Deleted user '{user.username}'",
                source_ip=source_ip,
            )
        )

    async def approve_user(
        self,
        user_id: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Approve a pending user's registration.

        Updates approval_status to 'approved'.

        Args:
            user_id: Target user ID.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            UserNotFound: If the user does not exist.
        """
        update_data = UserUpdate(approval_status="approved")
        user = await self._user_repo.update(user_id, update_data)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=user_id,
                action_type="user_approved",
                action_detail="User registration approved",
                source_ip=source_ip,
            )
        )

        return self._to_public(user)

    async def admin_reset_password(
        self,
        target_user_id: str,
        new_password: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Admin reset password for a target user.

        Validates the new password, hashes it, updates the user record,
        and increments token_version to invalidate all existing tokens
        for the target user.

        Args:
            target_user_id: ID of the user whose password is being reset.
            new_password: The new password (8-32 characters).
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            PasswordPolicyViolation: If new_password doesn't meet length requirements.
            UserNotFound: If the target user does not exist.
        """
        # Validate new password length (8-32)
        if not validate_password(new_password):
            raise PasswordPolicyViolation(
                "Password must be between 8 and 32 characters"
            )

        # Get target user (raises UserNotFound if not exists)
        user = await self._user_repo.get_by_id(target_user_id)
        if user is None:
            raise UserNotFound()

        # Hash new password and update user record
        new_hash = hash_password(new_password)
        update_data = UserUpdate(password_hash=new_hash)
        updated_user = await self._user_repo.update(target_user_id, update_data)

        # Increment token_version to invalidate all existing tokens
        await self._user_repo.increment_token_version(target_user_id)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=target_user_id,
                action_type="password_reset",
                action_detail=f"Password reset by admin for user '{user.username}'",
                source_ip=source_ip,
            )
        )

        return self._to_public(updated_user)

    async def reject_user(
        self,
        user_id: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Reject a pending user's registration.

        Updates approval_status to 'rejected' and increments token_version
        to invalidate any existing tokens.

        Args:
            user_id: Target user ID.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            UserNotFound: If the user does not exist.
        """
        # Increment token_version to invalidate tokens
        await self._user_repo.increment_token_version(user_id)

        # Update approval_status
        update_data = UserUpdate(approval_status="rejected")
        user = await self._user_repo.update(user_id, update_data)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=user_id,
                action_type="user_rejected",
                action_detail="User registration rejected",
                source_ip=source_ip,
            )
        )

        return self._to_public(user)

    async def suspend_user(
        self,
        target_user_id: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Suspend a user account.

        Sets account_status to 'suspended' and increments token_version
        to invalidate all existing tokens for the target user.

        Enforces:
        - Self-suspend protection: admin cannot suspend themselves.
        - Last-active-admin protection: cannot suspend the last active admin.

        Args:
            target_user_id: ID of the user to suspend.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            UserNotFound: If the target user does not exist.
            SelfSuspendDenied: If actor tries to suspend themselves.
            LastAdminProtection: If suspending would leave no active admin.
        """
        # Get target user
        target_user = await self._user_repo.get_by_id(target_user_id)
        if target_user is None:
            raise UserNotFound()

        # Self-suspend protection
        if target_user_id == actor_user_id:
            raise SelfSuspendDenied()

        # Last-active-admin protection
        if target_user.role == "admin" and target_user.account_status == "active":
            admin_count = await self._user_repo.count_by_role("admin", "active")
            if admin_count <= 1:
                raise LastAdminProtection()

        # Increment token_version to invalidate all existing tokens
        await self._user_repo.increment_token_version(target_user_id)

        # Update account_status to suspended
        update_data = UserUpdate(account_status="suspended")
        updated_user = await self._user_repo.update(target_user_id, update_data)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=target_user_id,
                action_type="account_suspended",
                action_detail=f"Account suspended for user '{target_user.username}'",
                source_ip=source_ip,
            )
        )

        return self._to_public(updated_user)

    async def activate_user(
        self,
        target_user_id: str,
        actor_user_id: str,
        source_ip: Optional[str] = None,
    ) -> UserPublic:
        """Activate a suspended user account.

        Sets account_status to 'active'.

        Args:
            target_user_id: ID of the user to activate.
            actor_user_id: ID of the admin performing the action.
            source_ip: Optional source IP address.

        Returns:
            Updated UserPublic.

        Raises:
            UserNotFound: If the target user does not exist.
        """
        # Get target user (verify existence)
        target_user = await self._user_repo.get_by_id(target_user_id)
        if target_user is None:
            raise UserNotFound()

        # Update account_status to active
        update_data = UserUpdate(account_status="active")
        updated_user = await self._user_repo.update(target_user_id, update_data)

        # Record audit log
        await self._audit_repo.append(
            AuditEntry(
                actor_user_id=actor_user_id,
                target_user_id=target_user_id,
                action_type="account_activated",
                action_detail=f"Account activated for user '{target_user.username}'",
                source_ip=source_ip,
            )
        )

        return self._to_public(updated_user)
