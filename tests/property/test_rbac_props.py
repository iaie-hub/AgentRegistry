"""Property-based tests for the RBAC engine.

Uses hypothesis to verify correctness properties of the RBAC permission matrix
and the authentication-before-authorization principle.
"""

import time
from uuid import uuid4

import jwt
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from httpx import ASGITransport, AsyncClient
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from agent_registry.auth.middleware import get_current_user
from agent_registry.auth.rbac import _check_role_permission, check_permission
from agent_registry.auth.token import SECRET_KEY
from agent_registry.user.models import User


# --- Strategies ---

# Valid roles
role_st = st.sampled_from(["admin", "operator", "viewer"])

# HTTP methods
http_method_st = st.sampled_from(["GET", "POST", "PUT", "DELETE"])

# Endpoint path segments for non-user-management endpoints
_non_user_resource_segments = ["agents", "coworks", "messages", "stats"]

# Strategy for non-user-management endpoint paths
non_user_endpoint_st = st.builds(
    lambda resource, suffix: f"/api/v1/{resource}{suffix}",
    resource=st.sampled_from(_non_user_resource_segments),
    suffix=st.sampled_from(["", "/123", "/abc-def", "/some/nested/path"]),
)

# Strategy for user-management endpoint paths
user_endpoint_st = st.builds(
    lambda suffix: f"/api/v1/users{suffix}",
    suffix=st.sampled_from(["", "/123", "/abc/role", "/abc/status", "/abc/approval"]),
)

# Strategy for the change-password endpoint (with optional trailing slash)
change_password_st = st.sampled_from([
    "/api/v1/auth/change-password",
    "/api/v1/auth/change-password/",
])

# Combined endpoint strategy: mix of user, non-user, and change-password paths
endpoint_st = st.one_of(non_user_endpoint_st, user_endpoint_st, change_password_st)


# --- Helper: compute expected permission from the matrix ---

def _expected_permission(role: str, path: str, method: str) -> bool:
    """Compute the expected permission result based on the design permission matrix.

    Permission matrix:
    - Admin: all endpoints, all methods
    - Operator: all methods on non-user endpoints, denied /api/v1/users/**
    - Viewer: GET only on non-user endpoints, denied writes and /api/v1/users/**
    - All authenticated: /api/v1/auth/change-password
    """
    # Admin has unrestricted access
    if role == "admin":
        return True

    # All authenticated users can access change-password
    if path.rstrip("/") == "/api/v1/auth/change-password":
        return True

    # User management endpoints are admin-only
    if path.startswith("/api/v1/users"):
        return False

    # For non-user-management endpoints:
    if role == "operator":
        return True

    if role == "viewer":
        return method == "GET"

    # Unknown role — deny
    return False


# --- Property 7: RBAC 权限矩阵一致性 ---
# Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
# For any (role, endpoint_path, method) triple, RBAC_Engine authorization
# decision strictly matches the predefined permission matrix.
# **Validates: Requirements 6.2, 6.3, 6.4, 6.5, 7.8, 10.3, 10.9**


class TestRbacPermissionMatrixProperty:
    """Property 7: RBAC permission matrix consistency.

    For any (role, endpoint, method) triple, _check_role_permission returns
    the expected result based on the permission matrix."""

    @settings(max_examples=200)
    @given(role=role_st, endpoint=endpoint_st, method=http_method_st)
    def test_permission_matrix_consistency(self, role, endpoint, method):
        # Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
        # **Validates: Requirements 6.2, 6.3, 6.4, 6.5, 7.8, 10.3, 10.9**
        expected = _expected_permission(role, endpoint, method)
        actual = _check_role_permission(role, endpoint, method)

        assert actual == expected, (
            f"Permission mismatch for ({role}, {endpoint!r}, {method}): "
            f"got {actual}, expected {expected}"
        )

    @settings(max_examples=100)
    @given(role=role_st, method=http_method_st)
    def test_admin_always_allowed(self, role, method):
        """Admin role should always be allowed regardless of endpoint or method."""
        # Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
        # **Validates: Requirements 6.2**
        # Test with various endpoint types
        for endpoint in [
            "/api/v1/users",
            "/api/v1/users/123",
            "/api/v1/agents",
            "/api/v1/coworks/456",
            "/api/v1/auth/change-password",
        ]:
            result = _check_role_permission("admin", endpoint, method)
            assert result is True, (
                f"Admin should always be allowed: endpoint={endpoint}, method={method}"
            )

    @settings(max_examples=100)
    @given(method=http_method_st)
    def test_operator_denied_user_management(self, method):
        """Operator should be denied access to user management endpoints."""
        # Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
        # **Validates: Requirements 6.3, 7.8**
        for endpoint in ["/api/v1/users", "/api/v1/users/123", "/api/v1/users/abc/role"]:
            result = _check_role_permission("operator", endpoint, method)
            assert result is False, (
                f"Operator should be denied user management: "
                f"endpoint={endpoint}, method={method}"
            )

    @settings(max_examples=100)
    @given(endpoint=non_user_endpoint_st)
    def test_viewer_get_only_on_non_user_endpoints(self, endpoint):
        """Viewer should only be allowed GET on non-user endpoints."""
        # Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
        # **Validates: Requirements 6.4**
        # GET should be allowed
        assert _check_role_permission("viewer", endpoint, "GET") is True, (
            f"Viewer should be allowed GET on {endpoint}"
        )
        # POST, PUT, DELETE should be denied
        for method in ["POST", "PUT", "DELETE"]:
            assert _check_role_permission("viewer", endpoint, method) is False, (
                f"Viewer should be denied {method} on {endpoint}"
            )

    @settings(max_examples=100)
    @given(role=role_st)
    def test_change_password_accessible_by_all_roles(self, role):
        """All authenticated roles can access change-password endpoint."""
        # Feature: user-auth-rbac, Property 7: RBAC 权限矩阵一致性
        # **Validates: Requirements 6.5**
        result = _check_role_permission(role, "/api/v1/auth/change-password", "POST")
        assert result is True, (
            f"Role {role} should be allowed to access change-password"
        )


# --- Property 8: 认证优先于授权 ---
# Feature: user-auth-rbac, Property 8: 认证优先于授权
# For any request with missing/expired/invalid tokens, the system returns
# 401 without performing any permission check.
# **Validates: Requirements 6.6**


def _create_test_app() -> FastAPI:
    """Create a minimal FastAPI app with auth middleware for testing.

    This app has a catch-all endpoint that requires authentication via
    the get_current_user dependency. If auth passes, it returns 200.
    The RBAC check_permission dependency is also applied.
    """
    app = FastAPI()

    # Set app state directly (no lifespan needed for tests)
    app.state.user_repo = None
    app.state.blocklist_repo = None
    app.state.audit_repo = None

    @app.api_route(
        "/api/v1/{path:path}",
        methods=["GET", "POST", "PUT", "DELETE"],
    )
    async def catch_all(
        path: str,
        current_user=Depends(check_permission),
    ):
        return JSONResponse(
            status_code=200,
            content={"success": True, "user": current_user.username if current_user else None},
        )

    return app


# Strategy for generating various invalid token scenarios
invalid_token_type_st = st.sampled_from(["missing", "expired", "invalid_signature", "malformed"])

# Strategy for target endpoints (including admin-only ones)
target_endpoint_st = st.sampled_from([
    "/api/v1/users",
    "/api/v1/users/123",
    "/api/v1/agents",
    "/api/v1/agents/456",
    "/api/v1/coworks",
    "/api/v1/stats",
    "/api/v1/messages",
    "/api/v1/auth/change-password",
])


def _make_expired_token() -> str:
    """Create a JWT token that is already expired."""
    now = int(time.time())
    payload = {
        "sub": str(uuid4()),
        "username": "testuser",
        "role": "admin",
        "token_version": 0,
        "jti": str(uuid4()),
        "iat": now - 90000,
        "exp": now - 3600,  # expired 1 hour ago
    }
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")


def _make_invalid_signature_token() -> str:
    """Create a JWT token signed with a wrong secret key."""
    now = int(time.time())
    payload = {
        "sub": str(uuid4()),
        "username": "testuser",
        "role": "admin",
        "token_version": 0,
        "jti": str(uuid4()),
        "iat": now,
        "exp": now + 86400,
    }
    return jwt.encode(payload, "wrong-secret-key-not-the-real-one", algorithm="HS256")


def _make_malformed_token() -> str:
    """Create a malformed token string that is not valid JWT."""
    return "not.a.valid.jwt.token.at.all"


class TestAuthBeforeAuthorizationProperty:
    """Property 8: Authentication takes priority over authorization.

    For any request with missing/expired/invalid tokens, the system returns
    HTTP 401 regardless of what endpoint is targeted, without performing
    any permission check logic."""

    @settings(max_examples=100)
    @given(
        token_type=invalid_token_type_st,
        endpoint=target_endpoint_st,
        method=http_method_st,
    )
    async def test_invalid_auth_returns_401_without_permission_check(
        self, token_type, endpoint, method
    ):
        # Feature: user-auth-rbac, Property 8: 认证优先于授权
        # **Validates: Requirements 6.6**
        app = _create_test_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Build headers based on token type
            headers = {}
            if token_type == "missing":
                # No Authorization header at all
                pass
            elif token_type == "expired":
                headers["Authorization"] = f"Bearer {_make_expired_token()}"
            elif token_type == "invalid_signature":
                headers["Authorization"] = f"Bearer {_make_invalid_signature_token()}"
            elif token_type == "malformed":
                headers["Authorization"] = f"Bearer {_make_malformed_token()}"

            # Make the request
            response = await client.request(method, endpoint, headers=headers)

            # All should return 401 regardless of endpoint
            assert response.status_code == 401, (
                f"Expected 401 for token_type={token_type}, "
                f"endpoint={endpoint}, method={method}, "
                f"got {response.status_code}: {response.text}"
            )

    @settings(max_examples=100)
    @given(endpoint=target_endpoint_st, method=http_method_st)
    async def test_missing_token_always_401(self, endpoint, method):
        """Requests without any Authorization header always get 401."""
        # Feature: user-auth-rbac, Property 8: 认证优先于授权
        # **Validates: Requirements 6.6**
        app = _create_test_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.request(method, endpoint)
            assert response.status_code == 401, (
                f"Expected 401 for missing token on {method} {endpoint}, "
                f"got {response.status_code}"
            )

    @settings(max_examples=100)
    @given(endpoint=target_endpoint_st, method=http_method_st)
    async def test_expired_token_always_401(self, endpoint, method):
        """Requests with expired tokens always get 401."""
        # Feature: user-auth-rbac, Property 8: 认证优先于授权
        # **Validates: Requirements 6.6**
        app = _create_test_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            headers = {"Authorization": f"Bearer {_make_expired_token()}"}
            response = await client.request(method, endpoint, headers=headers)
            assert response.status_code == 401, (
                f"Expected 401 for expired token on {method} {endpoint}, "
                f"got {response.status_code}"
            )
