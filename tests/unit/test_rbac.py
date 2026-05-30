"""Unit tests for the RBAC engine.

Tests the permission matrix logic and the FastAPI dependency behavior.
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException

from agent_registry.auth.rbac import (
    _check_role_permission,
    _is_change_password_path,
    _is_user_management_path,
    check_permission,
    require_role,
)
from agent_registry.user.models import User
from datetime import datetime, UTC


# ---------------------------------------------------------------------------
# Helper to create a User instance for testing
# ---------------------------------------------------------------------------

def _make_user(role: str = "viewer") -> User:
    return User(
        id="user-123",
        username="testuser",
        password_hash="$2b$12$fakehash",
        role=role,
        approval_status="approved",
        account_status="active",
        token_version=0,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


# ---------------------------------------------------------------------------
# Tests for _is_user_management_path
# ---------------------------------------------------------------------------

class TestIsUserManagementPath:
    def test_users_root(self):
        assert _is_user_management_path("/api/v1/users") is True

    def test_users_with_id(self):
        assert _is_user_management_path("/api/v1/users/abc-123") is True

    def test_users_nested(self):
        assert _is_user_management_path("/api/v1/users/abc/role") is True

    def test_agents_not_users(self):
        assert _is_user_management_path("/api/v1/agents") is False

    def test_auth_not_users(self):
        assert _is_user_management_path("/api/v1/auth/login") is False


# ---------------------------------------------------------------------------
# Tests for _is_change_password_path
# ---------------------------------------------------------------------------

class TestIsChangePasswordPath:
    def test_exact_match(self):
        assert _is_change_password_path("/api/v1/auth/change-password") is True

    def test_trailing_slash(self):
        assert _is_change_password_path("/api/v1/auth/change-password/") is True

    def test_login_not_change_password(self):
        assert _is_change_password_path("/api/v1/auth/login") is False

    def test_partial_match(self):
        assert _is_change_password_path("/api/v1/auth/change-password-extra") is False


# ---------------------------------------------------------------------------
# Tests for _check_role_permission (permission matrix)
# ---------------------------------------------------------------------------

class TestCheckRolePermission:
    """Verify the permission matrix matches the design document."""

    # --- Admin: full access ---
    @pytest.mark.parametrize("path,method", [
        ("/api/v1/agents", "GET"),
        ("/api/v1/agents/123", "POST"),
        ("/api/v1/agents/123", "PUT"),
        ("/api/v1/agents/123", "DELETE"),
        ("/api/v1/coworks", "GET"),
        ("/api/v1/coworks/123", "POST"),
        ("/api/v1/messages", "GET"),
        ("/api/v1/messages/send", "POST"),
        ("/api/v1/stats", "GET"),
        ("/api/v1/users", "GET"),
        ("/api/v1/users/123", "POST"),
        ("/api/v1/users/123", "PUT"),
        ("/api/v1/users/123", "DELETE"),
        ("/api/v1/auth/change-password", "POST"),
    ])
    def test_admin_allowed_everywhere(self, path, method):
        assert _check_role_permission("admin", path, method) is True

    # --- Operator: CRUD on non-user endpoints ---
    @pytest.mark.parametrize("path,method", [
        ("/api/v1/agents", "GET"),
        ("/api/v1/agents/123", "POST"),
        ("/api/v1/agents/123", "PUT"),
        ("/api/v1/agents/123", "DELETE"),
        ("/api/v1/coworks", "GET"),
        ("/api/v1/coworks/123", "POST"),
        ("/api/v1/coworks/123", "PUT"),
        ("/api/v1/coworks/123", "DELETE"),
        ("/api/v1/messages", "GET"),
        ("/api/v1/messages/send", "POST"),
        ("/api/v1/stats", "GET"),
        ("/api/v1/auth/change-password", "POST"),
    ])
    def test_operator_allowed_non_user_endpoints(self, path, method):
        assert _check_role_permission("operator", path, method) is True

    @pytest.mark.parametrize("path,method", [
        ("/api/v1/users", "GET"),
        ("/api/v1/users/123", "GET"),
        ("/api/v1/users", "POST"),
        ("/api/v1/users/123", "PUT"),
        ("/api/v1/users/123", "DELETE"),
    ])
    def test_operator_denied_user_endpoints(self, path, method):
        assert _check_role_permission("operator", path, method) is False

    # --- Viewer: GET only on non-user endpoints ---
    @pytest.mark.parametrize("path,method", [
        ("/api/v1/agents", "GET"),
        ("/api/v1/agents/123", "GET"),
        ("/api/v1/coworks", "GET"),
        ("/api/v1/coworks/123", "GET"),
        ("/api/v1/messages", "GET"),
        ("/api/v1/stats", "GET"),
        ("/api/v1/stats/overview", "GET"),
    ])
    def test_viewer_allowed_get_non_user(self, path, method):
        assert _check_role_permission("viewer", path, method) is True

    def test_viewer_allowed_change_password(self):
        assert _check_role_permission("viewer", "/api/v1/auth/change-password", "POST") is True

    @pytest.mark.parametrize("path,method", [
        ("/api/v1/agents/123", "POST"),
        ("/api/v1/agents/123", "PUT"),
        ("/api/v1/agents/123", "DELETE"),
        ("/api/v1/coworks/123", "POST"),
        ("/api/v1/coworks/123", "PUT"),
        ("/api/v1/coworks/123", "DELETE"),
        ("/api/v1/messages/send", "POST"),
    ])
    def test_viewer_denied_write_operations(self, path, method):
        assert _check_role_permission("viewer", path, method) is False

    @pytest.mark.parametrize("path,method", [
        ("/api/v1/users", "GET"),
        ("/api/v1/users/123", "GET"),
        ("/api/v1/users", "POST"),
        ("/api/v1/users/123", "PUT"),
        ("/api/v1/users/123", "DELETE"),
    ])
    def test_viewer_denied_user_endpoints(self, path, method):
        assert _check_role_permission("viewer", path, method) is False


# ---------------------------------------------------------------------------
# Tests for check_permission dependency
# ---------------------------------------------------------------------------

class TestCheckPermission:
    @pytest.mark.asyncio
    async def test_public_endpoint_passes_through(self):
        """When current_user is None (public endpoint), permission check is skipped."""
        request = MagicMock()
        result = await check_permission(request, current_user=None)
        assert result is None

    @pytest.mark.asyncio
    async def test_admin_allowed(self):
        """Admin user should pass permission check for any endpoint."""
        request = MagicMock()
        request.url.path = "/api/v1/users"
        request.method = "GET"
        user = _make_user("admin")
        result = await check_permission(request, current_user=user)
        assert result == user

    @pytest.mark.asyncio
    async def test_viewer_denied_post(self):
        """Viewer should be denied POST on agents endpoint."""
        request = MagicMock()
        request.url.path = "/api/v1/agents/123"
        request.method = "POST"
        user = _make_user("viewer")
        with pytest.raises(HTTPException) as exc_info:
            await check_permission(request, current_user=user)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["code"] == "PERMISSION_DENIED"

    @pytest.mark.asyncio
    async def test_operator_denied_users(self):
        """Operator should be denied access to user management endpoints."""
        request = MagicMock()
        request.url.path = "/api/v1/users/123"
        request.method = "GET"
        user = _make_user("operator")
        with pytest.raises(HTTPException) as exc_info:
            await check_permission(request, current_user=user)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["code"] == "PERMISSION_DENIED"


# ---------------------------------------------------------------------------
# Tests for require_role helper
# ---------------------------------------------------------------------------

class TestRequireRole:
    @pytest.mark.asyncio
    async def test_allowed_role(self):
        """User with matching role should pass."""
        checker = require_role("admin", "operator")
        user = _make_user("operator")
        result = await checker(current_user=user)
        assert result == user

    @pytest.mark.asyncio
    async def test_denied_role(self):
        """User without matching role should get 403."""
        checker = require_role("admin")
        user = _make_user("viewer")
        with pytest.raises(HTTPException) as exc_info:
            await checker(current_user=user)
        assert exc_info.value.status_code == 403
        assert exc_info.value.detail["code"] == "PERMISSION_DENIED"

    @pytest.mark.asyncio
    async def test_no_user_returns_401(self):
        """When no user is authenticated, should get 401."""
        checker = require_role("admin")
        with pytest.raises(HTTPException) as exc_info:
            await checker(current_user=None)
        assert exc_info.value.status_code == 401
