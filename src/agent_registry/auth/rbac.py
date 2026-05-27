"""RBAC (Role-Based Access Control) engine implemented as a FastAPI dependency.

Provides:
- `check_permission`: A dependency that enforces the permission matrix based on
  the current user's role, the request path, and the HTTP method.
- `require_role(*roles)`: A helper that returns a dependency checking if the
  current user has one of the specified roles.

Permission matrix:
- Admin: full access to all endpoints
- Operator: CRUD on agents, coworks, messages, stats; NO access to /users/**
- Viewer: GET only on agents, coworks, messages, stats; NO access to /users/**
- All authenticated users: access to /api/v1/auth/change-password
"""

from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request

from agent_registry.auth.middleware import get_current_user
from agent_registry.user.models import User


# Standard 403 response for permission denied.
_PERMISSION_DENIED_RESPONSE = {
    "success": False,
    "error": "Permission denied",
    "code": "PERMISSION_DENIED",
}


def _is_user_management_path(path: str) -> bool:
    """Check if the request path targets user management endpoints.

    User management endpoints match /api/v1/users/** pattern.
    """
    return path.startswith("/api/v1/users")


def _is_change_password_path(path: str) -> bool:
    """Check if the request path is the change-password endpoint.

    All authenticated users can access this endpoint regardless of role.
    """
    return path.rstrip("/") == "/api/v1/auth/change-password"


def _check_role_permission(role: str, path: str, method: str) -> bool:
    """Evaluate whether a role has permission for the given path and method.

    Args:
        role: User role ("admin", "operator", "viewer").
        path: Request URL path (e.g., "/api/v1/agents/123").
        method: HTTP method in uppercase (e.g., "GET", "POST").

    Returns:
        True if the role is permitted, False otherwise.
    """
    # Admin has unrestricted access to everything.
    if role == "admin":
        return True

    # All authenticated users can access change-password.
    if _is_change_password_path(path):
        return True

    # User management endpoints are admin-only.
    if _is_user_management_path(path):
        return False

    # For non-user-management endpoints:
    if role == "operator":
        # Operator can use any HTTP method on non-user endpoints.
        return True

    if role == "viewer":
        # Viewer can only perform GET requests on non-user endpoints.
        return method == "GET"

    # Unknown role — deny by default.
    return False


async def check_permission(
    request: Request,
    current_user: Optional[User] = Depends(get_current_user),
) -> Optional[User]:
    """FastAPI dependency that enforces RBAC permission checks.

    This dependency should be used after `get_current_user` in the dependency
    chain. For public endpoints (where current_user is None), it passes through
    without checking permissions.

    For authenticated requests, it evaluates the user's role against the
    permission matrix and raises HTTP 403 if access is denied.

    Args:
        request: The incoming FastAPI request.
        current_user: The authenticated user (from get_current_user dependency).

    Returns:
        The authenticated User if permission is granted, or None for public endpoints.

    Raises:
        HTTPException(403): If the user's role lacks permission for the endpoint.
    """
    # Public endpoints return None from get_current_user — skip RBAC.
    if current_user is None:
        return None

    path = request.url.path
    method = request.method.upper()

    if not _check_role_permission(current_user.role, path, method):
        raise HTTPException(status_code=403, detail=_PERMISSION_DENIED_RESPONSE)

    return current_user


def require_role(*roles: str) -> Callable:
    """Create a FastAPI dependency that checks if the current user has one of the specified roles.

    Usage:
        @router.get("/admin-only", dependencies=[Depends(require_role("admin"))])
        async def admin_endpoint(): ...

        @router.get("/ops", dependencies=[Depends(require_role("admin", "operator"))])
        async def ops_endpoint(): ...

    Args:
        *roles: One or more role strings that are permitted.

    Returns:
        A FastAPI dependency function that raises 403 if the user's role
        is not in the allowed set.
    """
    allowed_roles = set(roles)

    async def _role_checker(
        current_user: Optional[User] = Depends(get_current_user),
    ) -> User:
        """Check that the authenticated user has one of the required roles.

        Raises:
            HTTPException(401): If no user is authenticated (public endpoint bypass).
            HTTPException(403): If the user's role is not in the allowed set.
        """
        if current_user is None:
            raise HTTPException(status_code=401, detail={
                "success": False,
                "error": "Authentication required",
                "code": "TOKEN_INVALID",
            })

        if current_user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail=_PERMISSION_DENIED_RESPONSE)

        return current_user

    return _role_checker
