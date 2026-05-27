"""Tests for API Key authentication, repository, cache, and management endpoints."""

import os
import secrets
import pytest
import pytest_asyncio
from fastapi import FastAPI, Depends, Request
from fastapi.testclient import TestClient

from agent_registry.auth.cache import AuthCache
from agent_registry.auth.api_key_repository import SqliteApiKeyRepository
from agent_registry.auth.middleware import get_current_user
from agent_registry.user.models import User
from agent_registry.api.app import create_app
from agent_registry.models.config import ApiConfig


@pytest.mark.asyncio
class TestAuthCache:
    """Test unified in-memory AuthCache class."""

    async def test_token_caching(self):
        from datetime import datetime, timezone
        cache = AuthCache()
        jti = "test-jti-123"
        last_active = datetime.now(timezone.utc).isoformat()
        
        await cache.add_token(jti, last_active)
        assert jti in (await cache.get_all_active_tokens())
        
        # Test validation and sliding window touch
        is_valid = await cache.validate_and_touch_token(jti, window_minutes=30)
        assert is_valid is True
        
        # Test deletion
        await cache.remove_token(jti)
        assert jti not in (await cache.get_all_active_tokens())

    async def test_api_key_caching(self):
        cache = AuthCache()
        api_key = "api-ar-test-secret-key-value"
        user_id = "user-abc-123"
        
        await cache.add_api_key(api_key, user_id)
        cached_user = await cache.validate_api_key(api_key)
        assert cached_user == user_id
        
        # Test wrong key
        assert (await cache.validate_api_key("api-ar-wrong")) is None
        
        # Test deletion
        await cache.remove_api_key(api_key)
        assert (await cache.validate_api_key(api_key)) is None


@pytest.mark.asyncio
class TestSqliteApiKeyRepository:
    """Test SqliteApiKeyRepository persistence layer."""

    async def test_crud_operations(self, tmp_path):
        db_file = str(tmp_path / "test_registry.db")
        repo = SqliteApiKeyRepository(db_file)
        await repo.initialize()
        
        user_id = "user-123"
        key_value = "api-ar-" + secrets.token_hex(29)[:57]
        
        # Create
        record = await repo.create("Jenkins CI", user_id, key_value)
        assert record["name"] == "Jenkins CI"
        assert record["key_value"] == key_value
        assert record["user_id"] == user_id
        
        # List
        keys = await repo.list_by_user(user_id)
        assert len(keys) == 1
        assert keys[0]["id"] == record["id"]
        
        # Get by key
        fetched = await repo.get_by_key(key_value)
        assert fetched is not None
        assert fetched["name"] == "Jenkins CI"
        
        # Reset
        new_key_value = "api-ar-" + secrets.token_hex(29)[:57]
        reset_record = await repo.reset(record["id"], user_id, new_key_value)
        assert reset_record is not None
        assert reset_record["key_value"] == new_key_value
        
        # touch
        await repo.touch_key(new_key_value)
        touched = await repo.get_by_key(new_key_value)
        assert touched["last_used_at"] is not None
        
        # Delete
        success = await repo.delete(record["id"], user_id)
        assert success is True
        keys_after_delete = await repo.list_by_user(user_id)
        assert len(keys_after_delete) == 0


@pytest.fixture
def test_app_and_client(tmp_path):
    """Fixture to create a test database and configure the FastAPI TestClient."""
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
    
    from agent_registry.core.storage import InMemoryStorage
    
    # We create the app and mock the user list routes so authentication is triggered
    app = create_app(config, mq=None, storage=InMemoryStorage())
    
    with TestClient(app) as client:
        # Seed a test user directly in user_repo
        import asyncio
        from agent_registry.user.models import UserCreate
        from datetime import datetime, timezone
        
        async def seed_user():
            user_repo = app.state.user_repo
            user = UserCreate(
                id="user-test-id",
                username="testuser",
                password_hash="fake-hash",
                role="operator",
                approval_status="approved",
                account_status="active",
                created_at=datetime.now(timezone.utc)
            )
            await user_repo.create(user)
            
        # Run seeding synchronously
        loop = asyncio.get_event_loop()
        loop.run_until_complete(seed_user())
        
        yield client, app
        
        # Cleanup database files
        app.state.user_repo = None
        app.state.active_token_repo = None
        app.state.api_key_repo = None


def test_api_key_authentication_success(test_app_and_client):
    client, app = test_app_and_client
    
    # Generate an API key for the seeded user
    api_key_value = "api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"
    assert len(api_key_value) == 64
    
    # Add API key to database and memory cache
    import asyncio
    async def add_key():
        await app.state.api_key_repo.create("My Dev Key", "user-test-id", api_key_value)
        await app.state.auth_cache.add_api_key(api_key_value, "user-test-id")
        
    asyncio.get_event_loop().run_until_complete(add_key())
    
    # 1. Test query with X-API-Key header
    response = client.get("/api/v1/agents", headers={"X-API-Key": api_key_value})
    assert response.status_code == 200
    data = response.json()
    assert "agents" in data
    
    # 2. Test query with Authorization: Bearer <API_KEY> header
    response_bearer = client.get("/api/v1/agents", headers={"Authorization": f"Bearer {api_key_value}"})
    assert response_bearer.status_code == 200
    data_bearer = response_bearer.json()
    assert "agents" in data_bearer


def test_api_key_authentication_failure(test_app_and_client):
    client, _ = test_app_and_client
    
    # Query with non-existent API key
    response = client.get("/api/v1/agents", headers={"X-API-Key": "api-ar-nonexistent"})
    assert response.status_code == 401
    
    # Query with invalid prefix
    response_invalid = client.get("/api/v1/agents", headers={"X-API-Key": "invalid-prefix-value"})
    assert response_invalid.status_code == 401


def test_api_key_management_endpoints_reject_api_keys(test_app_and_client):
    """Enforce Requirement 5: API Key management routes reject API key authentication and return 403."""
    client, app = test_app_and_client
    
    # Generate API key and seed it
    api_key_value = "api-ar-my-secret-key-1234567890-test-val-length-sixtyfour-key-12"
    import asyncio
    async def add_key():
        await app.state.api_key_repo.create("My Dev Key", "user-test-id", api_key_value)
        await app.state.auth_cache.add_api_key(api_key_value, "user-test-id")
        
    asyncio.get_event_loop().run_until_complete(add_key())
    
    # Query /api-keys route using API Key authentication -> should raise 403 Forbidden
    response = client.get("/api/v1/api-keys", headers={"X-API-Key": api_key_value})
    assert response.status_code == 403
    assert response.json()["detail"] == "API Key management endpoints only support Token authentication"
