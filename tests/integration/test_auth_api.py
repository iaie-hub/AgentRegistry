"""Integration tests for auth API endpoints.

Tests the full HTTP request/response cycle through the auth routes using
FastAPI TestClient with a real SQLite database (temp file per test).

Requirements validated: 1.1, 2.1, 2.2, 2.4, 2.6, 4.1, 4.4, 4.7, 5.4, 11.2, 11.5, 12.1, 12.4
"""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from agent_registry.api.app import create_app
from agent_registry.models.config import ApiConfig


@pytest.fixture
def auth_client():
    """Provide a TestClient with fresh SQLite databases for each test."""
    tmp_registry = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp_registry.close()
    tmp_log = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp_log.close()

    os.environ["REGISTRY_DB_PATH"] = tmp_registry.name
    os.environ["REGISTRY_LOG_DB_PATH"] = tmp_log.name

    config = ApiConfig(
        enabled=True,
        host="127.0.0.1",
        port=8000,
        prefix="/api/v1",
        cors_origins=["*"],
    )
    app = create_app(config)

    with TestClient(app) as client:
        yield client

    # Cleanup
    os.environ.pop("REGISTRY_DB_PATH", None)
    os.environ.pop("REGISTRY_LOG_DB_PATH", None)
    if os.path.exists(tmp_registry.name):
        os.unlink(tmp_registry.name)
    if os.path.exists(tmp_log.name):
        os.unlink(tmp_log.name)


@pytest.fixture
def initialized_client(auth_client: TestClient):
    """Provide a TestClient with the admin account already initialized."""
    resp = auth_client.post(
        "/api/v1/auth/init",
        json={"password": "Admin1234!", "confirm_password": "Admin1234!"},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    return auth_client, token


# ---------------------------------------------------------------------------
# Init Status
# ---------------------------------------------------------------------------


class TestInitStatus:
    """Test GET /api/v1/auth/init-status endpoint."""

    def test_returns_uninitialized_when_no_users(self, auth_client: TestClient):
        """Requirement 1.1: Init_Guard detects no users exist."""
        resp = auth_client.get("/api/v1/auth/init-status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["initialized"] is False

    def test_returns_initialized_after_admin_created(
        self, initialized_client
    ):
        """Requirement 1.1: Init_Guard detects users exist after init."""
        client, _ = initialized_client
        resp = client.get("/api/v1/auth/init-status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["initialized"] is True


# ---------------------------------------------------------------------------
# Init Admin
# ---------------------------------------------------------------------------


class TestInitAdmin:
    """Test POST /api/v1/auth/init endpoint."""

    def test_creates_admin_and_returns_jwt(self, auth_client: TestClient):
        """Requirement 2.2, 2.4: Creates admin user and returns JWT token."""
        resp = auth_client.post(
            "/api/v1/auth/init",
            json={"password": "SecurePass1!", "confirm_password": "SecurePass1!"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "token" in data
        assert len(data["token"]) > 0

    def test_rejects_second_init(self, initialized_client):
        """Requirement 2.6: Rejects init when admin already exists."""
        client, _ = initialized_client
        resp = client.post(
            "/api/v1/auth/init",
            json={"password": "AnotherPass1!", "confirm_password": "AnotherPass1!"},
        )
        assert resp.status_code == 409
        data = resp.json()
        assert data["code"] == "INIT_ALREADY_DONE"

    def test_rejects_short_password(self, auth_client: TestClient):
        """Requirement 2.1: Password must be at least 8 characters."""
        resp = auth_client.post(
            "/api/v1/auth/init",
            json={"password": "short", "confirm_password": "short"},
        )
        # Pydantic validation rejects passwords < 8 chars at the schema level
        assert resp.status_code == 422

    def test_rejects_mismatched_passwords(self, auth_client: TestClient):
        """Requirement 2.1: Password and confirm must match."""
        resp = auth_client.post(
            "/api/v1/auth/init",
            json={"password": "ValidPass1!", "confirm_password": "Different1!"},
        )
        assert resp.status_code == 422
        data = resp.json()
        assert data["code"] == "PASSWORD_MISMATCH"


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------


class TestLogin:
    """Test POST /api/v1/auth/login endpoint."""

    def test_login_success(self, initialized_client):
        """Requirement 4.1: Valid credentials return JWT token."""
        client, _ = initialized_client
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Admin1234!"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "token" in data
        assert len(data["token"]) > 0

    def test_login_wrong_password(self, initialized_client):
        """Requirement 4.4: Wrong password returns generic INVALID_CREDENTIALS."""
        client, _ = initialized_client
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "WrongPassword!"},
        )
        assert resp.status_code == 401
        data = resp.json()
        assert data["code"] == "INVALID_CREDENTIALS"

    def test_login_nonexistent_user(self, initialized_client):
        """Requirement 4.4: Nonexistent user returns same INVALID_CREDENTIALS error."""
        client, _ = initialized_client
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "nobody", "password": "SomePass123!"},
        )
        assert resp.status_code == 401
        data = resp.json()
        assert data["code"] == "INVALID_CREDENTIALS"

    def test_login_same_error_for_wrong_user_and_wrong_password(
        self, initialized_client
    ):
        """Requirement 4.4, 4.5: Error responses are indistinguishable."""
        client, _ = initialized_client

        # Wrong user
        resp1 = client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent", "password": "SomePass123!"},
        )
        # Wrong password
        resp2 = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "WrongPassword!"},
        )

        assert resp1.status_code == resp2.status_code == 401
        data1 = resp1.json()
        data2 = resp2.json()
        assert data1["code"] == data2["code"] == "INVALID_CREDENTIALS"
        # Error messages should be identical
        assert data1["error"] == data2["error"]


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


class TestRegistration:
    """Test POST /api/v1/auth/register endpoint."""

    def test_register_creates_pending_user(self, initialized_client):
        """Requirement 11.2: Registration creates user with pending status."""
        client, _ = initialized_client
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "username": "newuser",
                "password": "NewUser123!",
                "confirm_password": "NewUser123!",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert "message" in data

    def test_pending_user_cannot_login(self, initialized_client):
        """Requirement 11.5: Pending user is rejected at login with ACCOUNT_PENDING."""
        client, _ = initialized_client

        # Register a new user
        client.post(
            "/api/v1/auth/register",
            json={
                "username": "pendinguser",
                "password": "PendUser123!",
                "confirm_password": "PendUser123!",
            },
        )

        # Try to login with the pending user
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "pendinguser", "password": "PendUser123!"},
        )
        assert resp.status_code == 403
        data = resp.json()
        assert data["code"] == "ACCOUNT_PENDING"

    def test_register_duplicate_username(self, initialized_client):
        """Requirement 11.3: Duplicate username is rejected."""
        client, _ = initialized_client

        # Register first time
        client.post(
            "/api/v1/auth/register",
            json={
                "username": "dupuser",
                "password": "DupUser123!",
                "confirm_password": "DupUser123!",
            },
        )

        # Register same username again
        resp = client.post(
            "/api/v1/auth/register",
            json={
                "username": "dupuser",
                "password": "DupUser456!",
                "confirm_password": "DupUser456!",
            },
        )
        assert resp.status_code == 409
        data = resp.json()
        assert data["code"] == "USERNAME_TAKEN"


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------


class TestLogout:
    """Test POST /api/v1/auth/logout endpoint."""

    def test_logout_blocklists_token(self, initialized_client):
        """Requirement 5.4: Logout adds token to blocklist, subsequent use rejected."""
        client, token = initialized_client

        # Logout
        resp = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

        # Try to use the same token for a protected endpoint
        resp = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    def test_logout_without_token_rejected(self, initialized_client):
        """Logout without auth token returns 401."""
        client, _ = initialized_client
        resp = client.post("/api/v1/auth/logout")
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Change Password
# ---------------------------------------------------------------------------


class TestChangePassword:
    """Test POST /api/v1/auth/change-password endpoint."""

    def test_change_password_success(self, initialized_client):
        """Requirement 12.1: Successful password change."""
        client, token = initialized_client

        resp = client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "Admin1234!",
                "new_password": "NewAdmin567!",
                "confirm_new_password": "NewAdmin567!",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True

    def test_change_password_invalidates_old_token(self, initialized_client):
        """Requirement 12.4: Old tokens are invalidated after password change."""
        client, token = initialized_client

        # Change password
        client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "Admin1234!",
                "new_password": "NewAdmin567!",
                "confirm_new_password": "NewAdmin567!",
            },
        )

        # Old token should now be rejected (token_version incremented)
        resp = client.post(
            "/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 401

    def test_change_password_can_login_with_new(self, initialized_client):
        """After password change, login works with new password."""
        client, token = initialized_client

        client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "Admin1234!",
                "new_password": "NewAdmin567!",
                "confirm_new_password": "NewAdmin567!",
            },
        )

        # Login with new password
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "NewAdmin567!"},
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True

    def test_change_password_wrong_current(self, initialized_client):
        """Requirement 12.2: Wrong current password is rejected."""
        client, token = initialized_client

        resp = client.post(
            "/api/v1/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "current_password": "WrongCurrent!",
                "new_password": "NewAdmin567!",
                "confirm_new_password": "NewAdmin567!",
            },
        )
        assert resp.status_code == 422
        data = resp.json()
        assert data["code"] == "CURRENT_PASSWORD_WRONG"


# ---------------------------------------------------------------------------
# Account Lockout
# ---------------------------------------------------------------------------


class TestAccountLockout:
    """Test account lockout after 5 failed login attempts."""

    def test_lockout_after_5_failures(self, initialized_client):
        """Requirement 4.7: Account locked after 5 failed attempts in 15 min."""
        client, _ = initialized_client

        # Make 5 failed login attempts
        for _ in range(5):
            client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "WrongPass!"},
            )

        # 6th attempt should be locked even with correct password
        resp = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Admin1234!"},
        )
        assert resp.status_code == 423
        data = resp.json()
        assert data["code"] == "ACCOUNT_LOCKED"

    def test_lockout_returns_423_for_subsequent_attempts(
        self, initialized_client
    ):
        """Requirement 4.7: All attempts after lockout return 423."""
        client, _ = initialized_client

        # Trigger lockout
        for _ in range(5):
            client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "WrongPass!"},
            )

        # Multiple subsequent attempts all return 423
        for _ in range(3):
            resp = client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "Admin1234!"},
            )
            assert resp.status_code == 423
            assert resp.json()["code"] == "ACCOUNT_LOCKED"
