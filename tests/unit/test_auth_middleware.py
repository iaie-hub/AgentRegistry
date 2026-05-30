"""Unit tests for JWT auth middleware (get_current_user dependency)."""

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import FastAPI, Depends, Request
from fastapi.testclient import TestClient

from agent_registry.auth.middleware import get_current_user, PUBLIC_ENDPOINTS
from agent_registry.auth.token import create_token, SECRET_KEY
from agent_registry.user.models import User

import jwt as pyjwt


def _make_user(
    user_id: str = None,
    username: str = "testuser",
    role: str = "operator",
    account_status: str = "active",
    token_version: int = 0,
) -> User:
    """Create a User instance for testing."""
    return User(
        id=user_id or str(uuid4()),
        username=username,
        password_hash="$2b$12$fakehashvalue",
        role=role,
        approval_status="approved",
        account_status=account_status,
        token_version=token_version,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


def _create_test_app(user_repo=None, blocklist_repo=None) -> FastAPI:
    """Create a minimal FastAPI app with the auth middleware wired up."""
    app = FastAPI()

    app.state.user_repo = user_repo
    app.state.blocklist_repo = blocklist_repo

    @app.get("/api/v1/auth/login")
    async def public_login():
        return {"message": "public"}

    @app.get("/api/v1/auth/register")
    async def public_register():
        return {"message": "public"}

    @app.get("/api/v1/auth/init-status")
    async def public_init_status():
        return {"message": "public"}

    @app.post("/api/v1/auth/init")
    async def public_init():
        return {"message": "public"}

    @app.get("/api/v1/agents")
    async def protected_agents(current_user: User = Depends(get_current_user)):
        return {"user_id": current_user.id, "username": current_user.username}

    @app.get("/api/v1/protected")
    async def protected_route(current_user: User = Depends(get_current_user)):
        return {"user_id": current_user.id}

    return app


class TestPublicEndpoints:
    """Public endpoints should bypass authentication."""

    def test_login_endpoint_is_public(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get("/api/v1/auth/login")
        assert resp.status_code == 200
        assert resp.json() == {"message": "public"}

    def test_register_endpoint_is_public(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get("/api/v1/auth/register")
        assert resp.status_code == 200

    def test_init_status_endpoint_is_public(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get("/api/v1/auth/init-status")
        assert resp.status_code == 200

    def test_init_endpoint_is_public(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.post("/api/v1/auth/init")
        assert resp.status_code == 200


class TestMissingToken:
    """Requests without a token to protected endpoints should get 401."""

    def test_no_auth_header_returns_401(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get("/api/v1/protected")
        assert resp.status_code == 401

    def test_empty_bearer_returns_401(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected", headers={"Authorization": "Bearer "}
        )
        assert resp.status_code == 401

    def test_non_bearer_scheme_returns_401(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected", headers={"Authorization": "Basic abc123"}
        )
        assert resp.status_code == 401


class TestInvalidToken:
    """Requests with invalid tokens should get 401."""

    def test_malformed_token_returns_401(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
        assert resp.status_code == 401

    def test_expired_token_returns_401(self):
        """A token with exp in the past should be rejected."""
        user = _make_user()
        # Create a token that's already expired
        payload = {
            "sub": user.id,
            "username": user.username,
            "role": user.role,
            "token_version": user.token_version,
            "jti": str(uuid4()),
            "iat": int(time.time()) - 90000,
            "exp": int(time.time()) - 3600,
        }
        expired_token = pyjwt.encode(payload, SECRET_KEY, algorithm="HS256")

        app = _create_test_app()
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert resp.status_code == 401

    def test_wrong_signature_returns_401(self):
        """A token signed with a different key should be rejected."""
        user = _make_user()
        payload = {
            "sub": user.id,
            "username": user.username,
            "role": user.role,
            "token_version": user.token_version,
            "jti": str(uuid4()),
            "iat": int(time.time()),
            "exp": int(time.time()) + 86400,
        }
        bad_token = pyjwt.encode(payload, "wrong-secret-key", algorithm="HS256")

        app = _create_test_app()
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {bad_token}"},
        )
        assert resp.status_code == 401


class TestBlocklist:
    """Tokens in the blocklist should be rejected."""

    def test_blocklisted_jti_returns_401(self):
        user = _make_user()
        token = create_token(user)

        # Decode to get the jti
        claims = pyjwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        jti = claims["jti"]

        # Mock blocklist that says this jti is blocked
        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=True)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    def test_non_blocklisted_jti_passes(self):
        user = _make_user()
        token = create_token(user)

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200


class TestTokenVersion:
    """Token version mismatch should result in 401."""

    def test_old_token_version_returns_401(self):
        """Token with version 0 should be rejected if user has version 1."""
        user = _make_user(token_version=0)
        token = create_token(user)

        # User in DB now has incremented token_version
        db_user = _make_user(
            user_id=user.id, username=user.username, token_version=1
        )

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=db_user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    def test_matching_token_version_passes(self):
        """Token with same version as user should pass."""
        user = _make_user(token_version=3)
        token = create_token(user)

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200


class TestAccountStatus:
    """Suspended accounts should be rejected."""

    def test_suspended_account_returns_401(self):
        user = _make_user(account_status="active")
        token = create_token(user)

        # User in DB is now suspended
        db_user = _make_user(
            user_id=user.id,
            username=user.username,
            account_status="suspended",
        )

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=db_user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    def test_active_account_passes(self):
        user = _make_user(account_status="active")
        token = create_token(user)

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200


class TestUserNotFound:
    """If the user no longer exists in DB, return 401."""

    def test_deleted_user_returns_401(self):
        user = _make_user()
        token = create_token(user)

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=None)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)
        client = TestClient(app)
        resp = client.get(
            "/api/v1/protected",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401


class TestRequestStateInjection:
    """Successful auth should inject current_user into request.state."""

    def test_current_user_injected_into_request_state(self):
        user = _make_user()
        token = create_token(user)

        blocklist_repo = AsyncMock()
        blocklist_repo.exists = AsyncMock(return_value=False)

        user_repo = AsyncMock()
        user_repo.get_by_id = AsyncMock(return_value=user)

        app = _create_test_app(user_repo=user_repo, blocklist_repo=blocklist_repo)

        # Add a route that checks request.state.current_user
        @app.get("/api/v1/check-state")
        async def check_state(
            request: Request, current_user: User = Depends(get_current_user)
        ):
            state_user = request.state.current_user
            return {
                "state_user_id": state_user.id,
                "dep_user_id": current_user.id,
                "match": state_user.id == current_user.id,
            }

        client = TestClient(app)
        resp = client.get(
            "/api/v1/check-state",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["match"] is True
        assert data["state_user_id"] == user.id


class TestErrorResponseFormat:
    """All 401 responses should use the same generic format."""

    def test_401_response_format_no_detail_leakage(self):
        app = _create_test_app()
        client = TestClient(app)
        resp = client.get("/api/v1/protected")
        assert resp.status_code == 401
        body = resp.json()
        detail = body["detail"]
        assert detail["success"] is False
        assert detail["error"] == "Authentication required"
        assert detail["code"] == "TOKEN_INVALID"
