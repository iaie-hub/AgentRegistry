"""Audit_Logger service.

Provides a high-level convenience API for recording security-relevant
audit log entries. Wraps the AuditLogRepository with a typed `log()` method
and defines an enum of valid action types for documentation and validation.

Requirements: 15.1, 15.2, 15.3, 15.4
"""

from enum import StrEnum
from typing import Optional

from agent_registry.audit.models import AuditEntry
from agent_registry.audit.repository import AuditLogRepository


class ActionType(StrEnum):
    """Valid audit log action types.

    Covers all security-relevant events defined in Requirements 15.1-15.3:
    - Authentication events (15.1): login_success, login_failed, account_locked, logout
    - User management events (15.2): user_created, user_deleted, role_changed,
      user_approved, user_rejected
    - Account/password events (15.3): password_changed, password_reset,
      account_suspended, account_activated
    """

    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILED = "login_failed"
    ACCOUNT_LOCKED = "account_locked"
    LOGOUT = "logout"
    USER_CREATED = "user_created"
    USER_DELETED = "user_deleted"
    ROLE_CHANGED = "role_changed"
    USER_APPROVED = "user_approved"
    USER_REJECTED = "user_rejected"
    PASSWORD_CHANGED = "password_changed"
    PASSWORD_RESET = "password_reset"
    ACCOUNT_SUSPENDED = "account_suspended"
    ACCOUNT_ACTIVATED = "account_activated"


class AuditLogger:
    """High-level audit logging service.

    Wraps an AuditLogRepository with a convenient `log()` method that
    constructs AuditEntry instances and appends them to the repository.

    Usage:
        audit_logger = AuditLogger(audit_repository)
        await audit_logger.log(
            actor_user_id="user-123",
            target_user_id="user-456",
            action_type=ActionType.ROLE_CHANGED,
            action_detail="Role changed to 'operator'",
            source_ip="192.168.1.1",
        )
    """

    def __init__(self, audit_repository: AuditLogRepository) -> None:
        """Initialize with an AuditLogRepository implementation.

        Args:
            audit_repository: The repository used to persist audit entries.
        """
        self._repo = audit_repository

    async def log(
        self,
        actor_user_id: str,
        target_user_id: Optional[str] = None,
        action_type: str | ActionType = "",
        action_detail: Optional[str] = None,
        source_ip: Optional[str] = None,
    ) -> None:
        """Record an audit log entry.

        Creates an AuditEntry with an auto-generated ID and timestamp,
        then appends it to the underlying repository.

        Args:
            actor_user_id: ID of the user performing the action.
            target_user_id: ID of the user affected by the action (if any).
            action_type: The type of action being recorded. Should be one of
                the ActionType enum values for consistency.
            action_detail: Optional human-readable description of the action.
            source_ip: Optional IP address of the request origin.
        """
        entry = AuditEntry(
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
            action_type=str(action_type),
            action_detail=action_detail,
            source_ip=source_ip,
        )
        await self._repo.append(entry)
