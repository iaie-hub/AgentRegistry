"""Tests for GET /api/v1/healthy endpoint.

Validates:
- Valid Bearer Token → 200 with {"success": true, "status": "healthy"}
- Valid X-API-Key header → 200 with {"success": true, "status": "healthy"}
- No credentials → 401
- Invalid credentials → 401

Requirements: 1.3, 1.4
"""

import asyncio
import os
import secrets
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from agent_registry.api.app import create_app
from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import ApiConfig
from agent_registry.user.models import UserCreate


@pytest.fixture
def healthy_app_and_client(tmp_path):
    """Create a fully-configured app with auth infrastructure for healthy endpoint tests."""
    registry_db = str(tmp_path / "registry.db")
    log_db = str(tmp_path / "registry_log.db")

    os.environ["REGISTRY_DB_PATH"] = registry_db
    os.environ["REGISTRY_LOG_DB_PATH"] = log_db

    config = ApiConfig(
        enabled=True,
        host="127.0.0.1",
        port=8000,
        prefix="/api/v1",
        cors_origins=["*"],
    )

    app = create_app(config, mq=None, storage=InMemoryStorage())

    with TestClient(app) as client:
        # Seed a test user
        async def seed_user():
            user_repo = app.state.user_repo
            user = UserCreate(
                id="user-healthy-test",
                username="healthuser",
                password_hash="fake-hash",
                role="admin",
                approval_status="approved",
                account_status="active",
                created_at=datetime.now(timezone.utc),
            )
            await user_repo.create(user)

        loop = asyncio.new_event_loop()
        loop.run_until_complete(seed_user())
        loop.close()

        yield client, app

    # Cleanup env vars
    os.environ.pop("REGISTRY_DB_PATH", None)
    os.environ.pop("REGISTRY_LOG_DB_PATH", None)


@pytest.fixture
def api_key_value():
    """Generate a valid 64-character API key with api-ar- prefix."""
    # api-ar- is 7 chars, need 57 more for total 64
    suffix = secrets.token_hex(29)[:57]
    key = f"api-ar-{suffix}"
    assert len(key) == 64
    return key


class TestHealthyEndpoint:
    """Tests for GET /api/v1/healthy."""

    def test_valid_api_key_returns_200(self, healthy_app_and_client, api_key_value):
        """Valid X-API-Key header → 200 with success response.

        Validates: Requirements 1.3
        """
        client, app = healthy_app_and_client

        # Register the API key in the repository and cache
        async def setup_key():
            await app.state.api_key_repo.create("Test Key", "user-healthy-test", api_key_value)
            await app.state.auth_cache.add_api_key(api_key_value, "user-healthy-test")

        loop = asyncio.new_event_loop()
        loop.run_until_complete(setup_key())
        loop.close()

        response = client.get("/api/v1/healthy", headers={"X-API-Key": api_key_value})
        assert response.status_code == 200
        data = response.json()
        assert data == {"success": True, "status": "healthy"}

    def test_valid_bearer_token_returns_200(self, healthy_app_and_client):
        """Valid Bearer Token → 200 with success response.

        Validates: Requirements 1.3
        """
        client, app = healthy_app_and_client

        # Create a valid JWT token for the test user
        from agent_registry.auth.token import create_token
        from agent_registry.user.models import User

        user = User(
            id="user-healthy-test",
            username="healthuser",
            password_hash="fake-hash",
            role="admin",
            token_version=0,
        )
        token = create_token(user)

        # Register the token's jti in the active token repo so sliding window passes
        import jwt as pyjwt

        decoded = pyjwt.decode(token, options={"verify_signature": False})
        jti = decoded["jti"]

        async def activate_token():
            last_active = datetime.now(timezone.utc).isoformat()
            await app.state.auth_cache.add_token(jti, last_active)

        loop = asyncio.new_event_loop()
        loop.run_until_complete(activate_token())
        loop.close()

        response = client.get(
            "/api/v1/healthy", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        data = response.json()
        assert data == {"success": True, "status": "healthy"}

    def test_no_credentials_returns_401(self, healthy_app_and_client):
        """No credentials → 401.

        Validates: Requirements 1.4
        """
        client, _ = healthy_app_and_client

        response = client.get("/api/v1/healthy")
        assert response.status_code == 401

    def test_invalid_api_key_returns_401(self, healthy_app_and_client):
        """Invalid API Key → 401.

        Validates: Requirements 1.4
        """
        client, _ = healthy_app_and_client

        response = client.get(
            "/api/v1/healthy",
            headers={"X-API-Key": "api-ar-invalid-key-that-does-not-exist-in-db-at-all-padding"},
        )
        assert response.status_code == 401

    def test_invalid_bearer_token_returns_401(self, healthy_app_and_client):
        """Invalid Bearer Token → 401.

        Validates: Requirements 1.4
        """
        client, _ = healthy_app_and_client

        response = client.get(
            "/api/v1/healthy",
            headers={"Authorization": "Bearer invalid-jwt-token-value"},
        )
        assert response.status_code == 401
