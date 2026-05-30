"""Tests for Clawhub Skill management API routes.

Validates upload, list, get, download, visibility update, and deletion of skills.
"""

import asyncio
import io
import os
import zipfile
from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient

from agent_registry.api.app import create_app
from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import ApiConfig
from agent_registry.user.models import UserCreate, User
from agent_registry.auth.token import create_token
import jwt as pyjwt


@pytest.fixture
def skill_app_and_client(tmp_path):
    """Create configured app with auth infrastructure for clawhub skill tests."""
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
        # Seed test users
        async def seed_users():
            user_repo = app.state.user_repo
            # Admin user
            await user_repo.create(UserCreate(
                id="user-admin",
                username="admin_user",
                password_hash="fake-hash",
                role="admin",
                approval_status="approved",
                account_status="active",
                created_at=datetime.now(timezone.utc),
            ))
            # Normal user 1 (Uploader)
            await user_repo.create(UserCreate(
                id="user-uploader",
                username="uploader_user",
                password_hash="fake-hash",
                role="viewer",
                approval_status="approved",
                account_status="active",
                created_at=datetime.now(timezone.utc),
            ))
            # Normal user 2 (Observer)
            await user_repo.create(UserCreate(
                id="user-observer",
                username="observer_user",
                password_hash="fake-hash",
                role="viewer",
                approval_status="approved",
                account_status="active",
                created_at=datetime.now(timezone.utc),
            ))

        loop = asyncio.new_event_loop()
        loop.run_until_complete(seed_users())
        loop.close()

        yield client, app

    # Cleanup env vars
    os.environ.pop("REGISTRY_DB_PATH", None)
    os.environ.pop("REGISTRY_LOG_DB_PATH", None)


def get_auth_headers(app, user_id, username, role):
    """Generate auth headers with a valid Bearer token for a given user."""
    user = User(
        id=user_id,
        username=username,
        password_hash="fake-hash",
        role=role,
        token_version=0,
    )
    token = create_token(user)
    decoded = pyjwt.decode(token, options={"verify_signature": False})
    jti = decoded["jti"]

    async def activate_token():
        last_active = datetime.now(timezone.utc).isoformat()
        await app.state.auth_cache.add_token(jti, last_active)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(activate_token())
    loop.close()

    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def dummy_zip():
    """Create a dummy ZIP in memory."""
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED, False) as zip_file:
        zip_file.writestr("SKILLS.md", "# Dummy Skill\nThis is a mock skill.")
    zip_buffer.seek(0)
    return zip_buffer.getvalue()


class TestClawhubSkills:
    """Clawhub Skill routes integration tests."""

    def test_unauthenticated_returns_401(self, skill_app_and_client):
        client, _ = skill_app_and_client
        response = client.get("/api/v1/clawhub/skill")
        assert response.status_code == 401

    def test_upload_skill_success(self, skill_app_and_client, dummy_zip):
        client, app = skill_app_and_client
        headers = get_auth_headers(app, "user-uploader", "uploader_user", "viewer")

        files = {"file": ("dummy.zip", dummy_zip, "application/zip")}
        data = {"name": "Test Skill", "description": "This is a test skill package."}

        response = client.post("/api/v1/clawhub/skill", headers=headers, data=data, files=files)
        assert response.status_code == 201
        res_data = response.json()
        assert res_data["success"] is True
        assert res_data["skill"]["name"] == "Test Skill"
        assert res_data["skill"]["description"] == "This is a test skill package."
        assert res_data["skill"]["visibility"] == "private"
        assert res_data["skill"]["uploader_id"] == "user-uploader"
        assert res_data["skill"]["uploader_name"] == "uploader_user"

    def test_list_and_access_control(self, skill_app_and_client, dummy_zip):
        client, app = skill_app_and_client
        uploader_headers = get_auth_headers(app, "user-uploader", "uploader_user", "viewer")
        observer_headers = get_auth_headers(app, "user-observer", "observer_user", "viewer")
        admin_headers = get_auth_headers(app, "user-admin", "admin_user", "admin")

        # 1. Upload private skill
        files = {"file": ("dummy.zip", dummy_zip, "application/zip")}
        data = {"name": "Private Skill", "description": "My secret skill."}
        response = client.post("/api/v1/clawhub/skill", headers=uploader_headers, data=data, files=files)
        skill_id = response.json()["skill"]["id"]

        # 2. Uploader lists skills -> should see it
        response = client.get("/api/v1/clawhub/skill", headers=uploader_headers)
        assert response.status_code == 200
        skills = response.json()["skills"]
        assert len(skills) == 1
        assert skills[0]["id"] == skill_id
        assert skills[0]["can_manage"] is True

        # 3. Observer lists skills -> should NOT see it since it's private
        response = client.get("/api/v1/clawhub/skill", headers=observer_headers)
        assert response.status_code == 200
        skills = response.json()["skills"]
        assert len(skills) == 0

        # 4. Observer requests detail directly -> should get 403 Forbidden
        response = client.get(f"/api/v1/clawhub/skill/{skill_id}", headers=observer_headers)
        assert response.status_code == 403

        # 5. Admin lists skills -> should see it since admin sees all
        response = client.get("/api/v1/clawhub/skill", headers=admin_headers)
        assert response.status_code == 200
        skills = response.json()["skills"]
        assert len(skills) == 1
        assert skills[0]["id"] == skill_id
        assert skills[0]["can_manage"] is True

        # 6. Admin requests detail directly -> should get 200 OK
        response = client.get(f"/api/v1/clawhub/skill/{skill_id}", headers=admin_headers)
        assert response.status_code == 200

    def test_update_visibility_and_download(self, skill_app_and_client, dummy_zip):
        client, app = skill_app_and_client
        uploader_headers = get_auth_headers(app, "user-uploader", "uploader_user", "viewer")
        observer_headers = get_auth_headers(app, "user-observer", "observer_user", "viewer")

        # Upload private skill
        files = {"file": ("dummy.zip", dummy_zip, "application/zip")}
        data = {"name": "Visibility Skill", "description": "Temp description"}
        response = client.post("/api/v1/clawhub/skill", headers=uploader_headers, data=data, files=files)
        skill_id = response.json()["skill"]["id"]

        # Observer attempts to download private skill -> should get 403
        response = client.get(f"/api/v1/clawhub/skill/{skill_id}/download", headers=observer_headers)
        assert response.status_code == 403

        # Observer attempts to toggle visibility -> should get 403
        response = client.put(f"/api/v1/clawhub/skill/{skill_id}/visibility", headers=observer_headers, json={"visibility": "public"})
        assert response.status_code == 403

        # Uploader changes visibility to public
        response = client.put(f"/api/v1/clawhub/skill/{skill_id}/visibility", headers=uploader_headers, json={"visibility": "public"})
        assert response.status_code == 200
        assert response.json()["skill"]["visibility"] == "public"

        # Observer lists skills -> should now see it
        response = client.get("/api/v1/clawhub/skill", headers=observer_headers)
        assert response.status_code == 200
        skills = response.json()["skills"]
        assert len(skills) == 1
        assert skills[0]["id"] == skill_id
        assert skills[0]["can_manage"] is False  # Observer cannot manage it

        # Observer downloads the public skill -> should succeed and return ZIP
        response = client.get(f"/api/v1/clawhub/skill/{skill_id}/download", headers=observer_headers)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        assert len(response.content) == len(dummy_zip)

    def test_delete_skill(self, skill_app_and_client, dummy_zip):
        client, app = skill_app_and_client
        uploader_headers = get_auth_headers(app, "user-uploader", "uploader_user", "viewer")
        observer_headers = get_auth_headers(app, "user-observer", "observer_user", "viewer")

        # Upload
        files = {"file": ("dummy.zip", dummy_zip, "application/zip")}
        data = {"name": "Deletable Skill", "description": "Going to be deleted."}
        response = client.post("/api/v1/clawhub/skill", headers=uploader_headers, data=data, files=files)
        skill_id = response.json()["skill"]["id"]
        file_path = response.json()["skill"]["file_path"]

        # Ensure file exists on disk
        assert os.path.exists(file_path)

        # Observer attempts to delete -> should get 403
        response = client.delete(f"/api/v1/clawhub/skill/{skill_id}", headers=observer_headers)
        assert response.status_code == 403

        # Uploader deletes
        response = client.delete(f"/api/v1/clawhub/skill/{skill_id}", headers=uploader_headers)
        assert response.status_code == 200
        assert response.json() == {"success": True, "message": "Skill deleted successfully"}

        # Ensure record deleted from DB
        response = client.get(f"/api/v1/clawhub/skill/{skill_id}", headers=uploader_headers)
        assert response.status_code == 404

        # Ensure physical file deleted from disk
        assert not os.path.exists(file_path)
