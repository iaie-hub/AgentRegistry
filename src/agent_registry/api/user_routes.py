"""User management API routes.

Provides admin-only endpoints for managing users:
- CRUD operations (create, list, get, delete)
- Role updates
- Approval workflow (approve/reject)
- Account status management (suspend/activate)
- Password reset
- Audit log retrieval

All routes require the 'admin' role via the require_role("admin") dependency.
"""

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from agent_registry.audit.repository import AuditLogRepository
from agent_registry.auth.middleware import get_current_user
from agent_registry.auth.password import hash_password, validate_password
from agent_registry.auth.rbac import require_role
from agent_registry.user.exceptions import (
    PasswordPolicyViolation,
    UserNotFound,
)
from agent_registry.user.models import User, UserFilter, UserPublic, UserUpdate
from agent_registry.user.repository import UserRepository
from agent_registry.user.service import UserService
from agent_registry.audit.models import AuditEntry

router = APIRouter(
    prefix="/api/v1/users",
    tags=["users"],
    dependencies=[Depends(get_current_user)],
)

# ─── Request/Response schemas ───


class CreateUserRequest(BaseModel):
    """Request body for creating a new user."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=32)
    role: Literal["admin", "operator", "viewer"]


class UpdateRoleRequest(BaseModel):
    """Request body for updating a user's role."""

    role: Literal["admin", "operator", "viewer"]


class UpdateApprovalRequest(BaseModel):
    """Request body for approving or rejecting a user."""

    approval_status: Literal["approved", "rejected"]


class UpdateStatusRequest(BaseModel):
    """Request body for suspending or activating a user."""

    account_status: Literal["active", "suspended"]


class ResetPasswordRequest(BaseModel):
    """Request body for admin password reset."""

    new_password: str = Field(min_length=8, max_length=32)


class UserListResponse(BaseModel):
    """Response for paginated user list."""

    success: bool = True
    users: list[UserPublic]
    total: int
    offset: int
    limit: int


class UserResponse(BaseModel):
    """Response for single user operations."""

    success: bool = True
    user: UserPublic


class DeleteResponse(BaseModel):
    """Response for delete operations."""

    success: bool = True
    message: str = "User deleted successfully"


class SessionInfo(BaseModel):
    """Active session information."""

    jti: str
    created_at: str
    last_active_at: str
    ip_address: Optional[str] = None


class SessionsResponse(BaseModel):
    """Response containing a list of user active sessions."""

    success: bool = True
    sessions: list[SessionInfo]


class AuditLogResponse(BaseModel):
    """Response for audit log retrieval."""

    success: bool = True
    logs: list[AuditEntry]
    total: int
    offset: int
    limit: int


# ─── Helpers ───


def _get_user_service(request: Request) -> UserService:
    """Build a UserService from app.state repositories."""
    return UserService(
        user_repository=request.app.state.user_repo,
        audit_repository=request.app.state.audit_repo,
    )


def _get_client_ip(request: Request) -> Optional[str]:
    """Extract client IP from request."""
    if request.client:
        return request.client.host
    return None


# ─── Routes ───


@router.get("", response_model=UserListResponse)
async def list_users(
    request: Request,
    offset: int = 0,
    limit: int = 20,
    approval_status: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    """List users with pagination and optional approval_status filter.

    Query params:
        offset: Number of records to skip (default 0).
        limit: Maximum records to return (default 20).
        approval_status: Optional filter ('pending', 'approved', 'rejected').
    """
    active_token_repo = request.app.state.active_token_repo
    online_user_ids = await active_token_repo.get_online_user_ids() if active_token_repo else set()

    if current_user.role != "admin":
        return UserListResponse(
            users=[
                UserPublic(
                    id=current_user.id,
                    username=current_user.username,
                    role=current_user.role,
                    account_status=current_user.account_status,
                    approval_status=current_user.approval_status,
                    created_at=current_user.created_at,
                    updated_at=current_user.updated_at,
                    is_online=current_user.id in online_user_ids
                )
            ],
            total=1,
            offset=0,
            limit=1
        )

    user_filter = None
    if approval_status is not None:
        user_filter = UserFilter(approval_status=approval_status)

    service = _get_user_service(request)
    users, total = await service.list_users(
        offset=offset, limit=limit, filter=user_filter
    )

    for u in users:
        u.is_online = u.id in online_user_ids

    return UserListResponse(
        users=users,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.post("", response_model=UserResponse, status_code=201)
async def create_user(
    request: Request,
    body: CreateUserRequest,
    current_user: User = Depends(require_role("admin")),
):
    """Create a new user (Admin only).

    The created user will have approval_status='approved' since it's
    admin-initiated.
    """
    service = _get_user_service(request)
    user = await service.create_user(
        username=body.username,
        password=body.password,
        role=body.role,
        actor_user_id=current_user.id,
        source_ip=_get_client_ip(request),
    )

    return UserResponse(user=user)


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    request: Request,
    user_id: str,
    current_user: User = Depends(get_current_user),
):
    """Get user details by ID."""
    if current_user.role != "admin" and current_user.id != user_id:
        from agent_registry.auth.exceptions import AuthError
        raise AuthError(403, "FORBIDDEN", "Forbidden")

    service = _get_user_service(request)
    user = await service.get_user(user_id)
    return UserResponse(user=user)


@router.put("/{user_id}/role", response_model=UserResponse)
async def update_role(
    request: Request,
    user_id: str,
    body: UpdateRoleRequest,
    current_user: User = Depends(require_role("admin")),
):
    """Update a user's role."""
    service = _get_user_service(request)
    user = await service.update_role(
        user_id=user_id,
        new_role=body.role,
        actor_user_id=current_user.id,
        source_ip=_get_client_ip(request),
    )
    return UserResponse(user=user)


@router.put("/{user_id}/approval", response_model=UserResponse)
async def update_approval(
    request: Request,
    user_id: str,
    body: UpdateApprovalRequest,
    current_user: User = Depends(require_role("admin")),
):
    """Approve or reject a user's registration."""
    service = _get_user_service(request)

    if body.approval_status == "approved":
        user = await service.approve_user(
            user_id=user_id,
            actor_user_id=current_user.id,
            source_ip=_get_client_ip(request),
        )
    else:
        user = await service.reject_user(
            user_id=user_id,
            actor_user_id=current_user.id,
            source_ip=_get_client_ip(request),
        )

    return UserResponse(user=user)


@router.put("/{user_id}/status", response_model=UserResponse)
async def update_status(
    request: Request,
    user_id: str,
    body: UpdateStatusRequest,
    current_user: User = Depends(require_role("admin")),
):
    """Suspend or activate a user account.

    Delegates to UserService.suspend_user / activate_user which enforce:
    - Admin cannot suspend themselves
    - Cannot suspend the last active admin
    """
    service = _get_user_service(request)

    if body.account_status == "suspended":
        user = await service.suspend_user(
            target_user_id=user_id,
            actor_user_id=current_user.id,
            source_ip=_get_client_ip(request),
        )
    else:
        user = await service.activate_user(
            target_user_id=user_id,
            actor_user_id=current_user.id,
            source_ip=_get_client_ip(request),
        )

    return UserResponse(user=user)


@router.post("/{user_id}/reset-password", response_model=UserResponse)
async def reset_password(
    request: Request,
    user_id: str,
    body: ResetPasswordRequest,
    current_user: User = Depends(get_current_user),
):
    """Admin or self reset password for a user.

    Hashes the new password, updates the user record, and increments
    token_version to invalidate all existing tokens for the target user.
    """
    if current_user.role != "admin" and current_user.id != user_id:
        from agent_registry.auth.exceptions import AuthError
        raise AuthError(403, "FORBIDDEN", "Forbidden")

    user_repo: UserRepository = request.app.state.user_repo
    audit_repo: AuditLogRepository = request.app.state.audit_repo

    # Verify target user exists
    target_user = await user_repo.get_by_id(user_id)
    if target_user is None:
        raise UserNotFound()

    # Validate password
    if not validate_password(body.new_password):
        raise PasswordPolicyViolation(
            "Password must be between 8 and 32 characters"
        )

    # Hash new password and update
    new_hash = hash_password(body.new_password)
    update_data = UserUpdate(password_hash=new_hash)
    updated_user = await user_repo.update(user_id, update_data)

    # Increment token_version to invalidate all existing tokens
    await user_repo.increment_token_version(user_id)

    source_ip = _get_client_ip(request)

    # Record audit log
    await audit_repo.append(
        AuditEntry(
            actor_user_id=current_user.id,
            target_user_id=user_id,
            action_type="password_reset",
            action_detail=f"Password reset by admin for user '{target_user.username}'",
            source_ip=source_ip,
        )
    )

    return UserResponse(
        user=UserPublic(
            id=updated_user.id,
            username=updated_user.username,
            role=updated_user.role,
            approval_status=updated_user.approval_status,
            account_status=updated_user.account_status,
            created_at=updated_user.created_at,
            updated_at=updated_user.updated_at,
        )
    )


@router.delete("/{user_id}", response_model=DeleteResponse)
async def delete_user(
    request: Request,
    user_id: str,
    current_user: User = Depends(require_role("admin")),
):
    """Delete a user account.

    Enforces last-admin protection: cannot delete the last active admin.
    """
    service = _get_user_service(request)
    await service.delete_user(
        user_id=user_id,
        actor_user_id=current_user.id,
        source_ip=_get_client_ip(request),
    )
    return DeleteResponse()


@router.get("/{user_id}/audit-logs", response_model=AuditLogResponse)
async def get_user_audit_logs(
    request: Request,
    user_id: str,
    offset: int = 0,
    limit: int = 50,
    current_user: User = Depends(get_current_user),
):
    """Get audit logs for a specific user.

    Returns all audit entries where the user is either the actor or the target.
    """
    if current_user.role != "admin" and current_user.id != user_id:
        from agent_registry.auth.exceptions import AuthError
        raise AuthError(403, "FORBIDDEN", "Forbidden")

    audit_repo: AuditLogRepository = request.app.state.audit_repo

    # Verify user exists
    user_repo: UserRepository = request.app.state.user_repo
    target_user = await user_repo.get_by_id(user_id)
    if target_user is None:
        raise UserNotFound()

    logs, total = await audit_repo.list_by_user(
        user_id=user_id, offset=offset, limit=limit
    )

    return AuditLogResponse(
        logs=logs,
        total=total,
        offset=offset,
        limit=limit,
    )


@router.get("/{user_id}/sessions", response_model=SessionsResponse)
async def get_user_sessions(
    request: Request,
    user_id: str,
    current_user: User = Depends(get_current_user),
):
    """Get active login sessions for a user."""
    if current_user.role != "admin" and current_user.id != user_id:
        from agent_registry.auth.exceptions import AuthError
        raise AuthError(403, "FORBIDDEN", "Forbidden")

    active_token_repo = request.app.state.active_token_repo
    if not active_token_repo:
        return SessionsResponse(sessions=[])

    sessions = await active_token_repo.get_sessions_by_user(user_id)
    return SessionsResponse(
        sessions=[
            SessionInfo(
                jti=s["jti"],
                created_at=s["created_at"],
                last_active_at=s["last_active_at"],
                ip_address=s.get("ip_address"),
            )
            for s in sessions
        ]
    )


@router.delete("/{user_id}/sessions/{jti}", response_model=DeleteResponse)
async def force_logout_session(
    request: Request,
    user_id: str,
    jti: str,
    current_user: User = Depends(get_current_user),
):
    """Force logout a specific active session."""
    if current_user.role != "admin" and current_user.id != user_id:
        from agent_registry.auth.exceptions import AuthError
        raise AuthError(403, "FORBIDDEN", "Forbidden")

    active_token_repo = request.app.state.active_token_repo
    if active_token_repo:
        sessions = await active_token_repo.get_sessions_by_user(user_id)
        session_ip = None
        for s in sessions:
            if s["jti"] == jti:
                session_ip = s.get("ip_address")
                break

        await active_token_repo.remove_token(jti)

        # Record audit log
        audit_repo = request.app.state.audit_repo
        user_repo = request.app.state.user_repo
        target_username = "unknown"
        if user_repo:
            target_user = await user_repo.get_by_id(user_id)
            if target_user:
                target_username = target_user.username

        if audit_repo:
            await audit_repo.append(
                AuditEntry(
                    actor_user_id=current_user.id,
                    target_user_id=user_id,
                    action_type="forced_logout",
                    action_detail=f"Forced logout of session {jti} for user '{target_username}' (IP: {session_ip or 'unknown'})",
                    source_ip=_get_client_ip(request),
                )
            )

    return DeleteResponse(message="Session logged out successfully")
