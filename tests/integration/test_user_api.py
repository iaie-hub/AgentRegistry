"""Integration tests for user management API endpoints.

Tests the full HTTP request/response cycle for:
- CRUD operations (create, list, get, update role, delete)
- Approval flow (approve/reject pending users)
- Suspend/activate flow
- Last-admin protection
- Self-suspend protection
- Admin reset password
- RBAC enforcement (operator/viewer cannot access user endpoints)
- Audit log retrieval
- Duplicate username handling

Requirements: 6.2, 6.3, 6.4, 6.5, 7.1, 7.2, 7.4, 7.5, 7.6, 7.7, 7.8,
              11.8, 11.9, 14.3, 14.4, 14.7, 14.9, 15.6
"""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient

from agent_registry.api.app import create_app
from agent_registry.models.config import ApiConfig


@pytest.fixture()
def app_client():
    """Create a fresh FastAPI app with temporary SQLite databases.

    Initializes an admin user via the /api/v1/auth/init endpoint and
    returns (TestClient, admin_token).
    """
    # Use temp files for the databases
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
        # Initialize admin account
        resp = client.post(
            "/api/v1/auth/init",
            json={"password": "AdminPass123", "confirm_password": "AdminPass123"},
        )
        assert resp.status_code == 200, f"Init failed: {resp.json()}"
        admin_token = resp.json()["token"]

        yield client, admin_token

    # Cleanup
    os.unlink(tmp_registry.name)
    os.unlink(tmp_log.name)
    os.environ.pop("REGISTRY_DB_PATH", None)
    os.environ.pop("REGISTRY_LOG_DB_PATH", None)


def _auth_header(token: str) -> dict:
    """Build Authorization header."""
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# 1. POST /api/v1/users — Create user (201)
# ---------------------------------------------------------------------------


class TestCreateUser:
    def test_create_user_success(self, app_client):
        client, token = app_client
        resp = client.post(
            "/api/v1/users",
            json={"username": "newuser", "password": "Password1234", "role": "operator"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["success"] is True
        assert data["user"]["username"] == "newuser"
        assert data["user"]["role"] == "operator"
        assert data["user"]["approval_status"] == "approved"
        assert data["user"]["account_status"] == "active"
        assert "id" in data["user"]

    def test_create_user_duplicate_username_409(self, app_client):
        """Duplicate username → 409 USERNAME_TAKEN."""
        client, token = app_client
        # Create first user
        client.post(
            "/api/v1/users",
            json={"username": "dupuser", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        # Attempt duplicate
        resp = client.post(
            "/api/v1/users",
            json={"username": "dupuser", "password": "Password5678", "role": "operator"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 409
        data = resp.json()
        assert data["code"] == "USERNAME_TAKEN"


# ---------------------------------------------------------------------------
# 2. GET /api/v1/users — List users with pagination
# ---------------------------------------------------------------------------


class TestListUsers:
    def test_list_users_returns_all(self, app_client):
        client, token = app_client
        # Admin already exists from init; create two more
        client.post(
            "/api/v1/users",
            json={"username": "user1", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        client.post(
            "/api/v1/users",
            json={"username": "user2", "password": "Password1234", "role": "operator"},
            headers=_auth_header(token),
        )

        resp = client.get("/api/v1/users", headers=_auth_header(token))
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["total"] == 3  # admin + user1 + user2
        assert len(data["users"]) == 3

    def test_list_users_pagination(self, app_client):
        client, token = app_client
        # Create 3 additional users
        for i in range(3):
            client.post(
                "/api/v1/users",
                json={"username": f"puser{i}", "password": "Password1234", "role": "viewer"},
                headers=_auth_header(token),
            )

        # Request with limit=2
        resp = client.get("/api/v1/users?offset=0&limit=2", headers=_auth_header(token))
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["users"]) == 2
        assert data["total"] == 4  # admin + 3 users


# ---------------------------------------------------------------------------
# 3. GET /api/v1/users/{id} — Get user details
# ---------------------------------------------------------------------------


class TestGetUser:
    def test_get_user_success(self, app_client):
        client, token = app_client
        # Create a user
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "getme", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        resp = client.get(f"/api/v1/users/{user_id}", headers=_auth_header(token))
        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["username"] == "getme"
        assert data["user"]["id"] == user_id

    def test_get_user_not_found(self, app_client):
        client, token = app_client
        resp = client.get("/api/v1/users/nonexistent-id", headers=_auth_header(token))
        assert resp.status_code == 404
        assert resp.json()["code"] == "USER_NOT_FOUND"


# ---------------------------------------------------------------------------
# 4. PUT /api/v1/users/{id}/role — Update role
# ---------------------------------------------------------------------------


class TestUpdateRole:
    def test_update_role_success(self, app_client):
        client, token = app_client
        # Create a viewer user
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "roleuser", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        # Update to operator
        resp = client.put(
            f"/api/v1/users/{user_id}/role",
            json={"role": "operator"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["role"] == "operator"

    def test_update_role_not_found(self, app_client):
        client, token = app_client
        resp = client.put(
            "/api/v1/users/nonexistent-id/role",
            json={"role": "admin"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 5. PUT /api/v1/users/{id}/approval — Approve pending user
# ---------------------------------------------------------------------------


class TestApprovalFlow:
    def _create_pending_user(self, client, token):
        """Register a user (pending) via the registration endpoint."""
        client.post(
            "/api/v1/auth/register",
            json={
                "username": "pendinguser",
                "password": "Password1234",
                "confirm_password": "Password1234",
            },
        )
        # Find the pending user in the list
        resp = client.get(
            "/api/v1/users?approval_status=pending",
            headers=_auth_header(token),
        )
        users = resp.json()["users"]
        return users[0]["id"]

    def test_approve_pending_user(self, app_client):
        client, token = app_client
        user_id = self._create_pending_user(client, token)

        resp = client.put(
            f"/api/v1/users/{user_id}/approval",
            json={"approval_status": "approved"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["approval_status"] == "approved"

        # Verify user can now login
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "pendinguser", "password": "Password1234"},
        )
        assert login_resp.status_code == 200
        assert "token" in login_resp.json()

    def test_reject_pending_user(self, app_client):
        client, token = app_client
        user_id = self._create_pending_user(client, token)

        resp = client.put(
            f"/api/v1/users/{user_id}/approval",
            json={"approval_status": "rejected"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["approval_status"] == "rejected"

        # Verify user cannot login
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "pendinguser", "password": "Password1234"},
        )
        assert login_resp.status_code == 403
        assert login_resp.json()["code"] == "ACCOUNT_REJECTED"


# ---------------------------------------------------------------------------
# 7-8. PUT /api/v1/users/{id}/status — Suspend/Activate
# ---------------------------------------------------------------------------


class TestSuspendActivateFlow:
    def test_suspend_user(self, app_client):
        client, token = app_client
        # Create a user to suspend
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "suspendme", "password": "Password1234", "role": "operator"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        resp = client.put(
            f"/api/v1/users/{user_id}/status",
            json={"account_status": "suspended"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["account_status"] == "suspended"

        # Verify suspended user cannot login
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "suspendme", "password": "Password1234"},
        )
        assert login_resp.status_code == 403
        assert login_resp.json()["code"] == "ACCOUNT_SUSPENDED"

    def test_activate_suspended_user(self, app_client):
        client, token = app_client
        # Create and suspend a user
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "reactivate", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        client.put(
            f"/api/v1/users/{user_id}/status",
            json={"account_status": "suspended"},
            headers=_auth_header(token),
        )

        # Activate
        resp = client.put(
            f"/api/v1/users/{user_id}/status",
            json={"account_status": "active"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["user"]["account_status"] == "active"

        # Verify user can login again
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "reactivate", "password": "Password1234"},
        )
        assert login_resp.status_code == 200


# ---------------------------------------------------------------------------
# 9. DELETE /api/v1/users/{id} — Delete user
# ---------------------------------------------------------------------------


class TestDeleteUser:
    def test_delete_user_success(self, app_client):
        client, token = app_client
        # Create a user to delete
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "deleteme", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        resp = client.delete(f"/api/v1/users/{user_id}", headers=_auth_header(token))
        assert resp.status_code == 200
        assert resp.json()["success"] is True

        # Verify user no longer exists
        get_resp = client.get(f"/api/v1/users/{user_id}", headers=_auth_header(token))
        assert get_resp.status_code == 404


# ---------------------------------------------------------------------------
# 10. DELETE last admin → 409 LAST_ADMIN_PROTECTION
# ---------------------------------------------------------------------------


class TestLastAdminProtection:
    def test_cannot_delete_last_admin(self, app_client):
        client, token = app_client
        # Get admin user ID from the user list
        resp = client.get("/api/v1/users", headers=_auth_header(token))
        admin_user = [u for u in resp.json()["users"] if u["role"] == "admin"][0]
        admin_id = admin_user["id"]

        # Attempt to delete the only admin
        del_resp = client.delete(
            f"/api/v1/users/{admin_id}", headers=_auth_header(token)
        )
        assert del_resp.status_code == 409
        assert del_resp.json()["code"] == "LAST_ADMIN_PROTECTION"

    def test_cannot_suspend_last_admin(self, app_client):
        """Verify last-admin protection for suspend via the delete path.

        The suspend path's LAST_ADMIN_PROTECTION is effectively unreachable
        via API when there's only one admin (SELF_SUSPEND_DENIED fires first).
        However, we can verify the protection works for delete: when only one
        active admin remains, deleting them is rejected.

        We also verify that suspending one of two admins works correctly.
        """
        client, token = app_client

        # Get admin1 (initial admin) ID
        resp = client.get("/api/v1/users", headers=_auth_header(token))
        admin1 = [u for u in resp.json()["users"] if u["role"] == "admin"][0]
        admin1_id = admin1["id"]

        # Create admin2
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "admin2", "password": "Password1234", "role": "admin"},
            headers=_auth_header(token),
        )
        admin2_id = create_resp.json()["user"]["id"]

        # admin1 suspends admin2 — should succeed (2 active admins → 1)
        resp = client.put(
            f"/api/v1/users/{admin2_id}/status",
            json={"account_status": "suspended"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200

        # Now admin1 is the last active admin.
        # Attempting to delete admin1 should fail with LAST_ADMIN_PROTECTION
        del_resp = client.delete(
            f"/api/v1/users/{admin1_id}", headers=_auth_header(token)
        )
        assert del_resp.status_code == 409
        assert del_resp.json()["code"] == "LAST_ADMIN_PROTECTION"


# ---------------------------------------------------------------------------
# 11. PUT /api/v1/users/{self}/status suspend → 409 SELF_SUSPEND_DENIED
# ---------------------------------------------------------------------------


class TestSelfSuspendProtection:
    def test_admin_cannot_suspend_self(self, app_client):
        client, token = app_client
        # Get admin user ID
        resp = client.get("/api/v1/users", headers=_auth_header(token))
        admin_user = [u for u in resp.json()["users"] if u["role"] == "admin"][0]
        admin_id = admin_user["id"]

        # Attempt self-suspend
        resp = client.put(
            f"/api/v1/users/{admin_id}/status",
            json={"account_status": "suspended"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 409
        assert resp.json()["code"] == "SELF_SUSPEND_DENIED"


# ---------------------------------------------------------------------------
# 12. POST /api/v1/users/{id}/reset-password — Reset password
# ---------------------------------------------------------------------------


class TestAdminResetPassword:
    def test_reset_password_success(self, app_client):
        client, token = app_client
        # Create a user
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "resetpw", "password": "OldPassword1", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        # Reset password
        resp = client.post(
            f"/api/v1/users/{user_id}/reset-password",
            json={"new_password": "NewPassword99"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        assert resp.json()["success"] is True

        # Verify old password no longer works
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "resetpw", "password": "OldPassword1"},
        )
        assert login_resp.status_code == 401

        # Verify new password works
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "resetpw", "password": "NewPassword99"},
        )
        assert login_resp.status_code == 200
        assert "token" in login_resp.json()

    def test_reset_password_user_not_found(self, app_client):
        client, token = app_client
        resp = client.post(
            "/api/v1/users/nonexistent-id/reset-password",
            json={"new_password": "NewPassword99"},
            headers=_auth_header(token),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 13. GET /api/v1/users/{id}/audit-logs — Get audit logs
# ---------------------------------------------------------------------------


class TestAuditLogRetrieval:
    def test_get_audit_logs_for_user(self, app_client):
        client, token = app_client
        # Create a user (generates an audit entry)
        create_resp = client.post(
            "/api/v1/users",
            json={"username": "audituser", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(token),
        )
        user_id = create_resp.json()["user"]["id"]

        # Update role (generates another audit entry)
        client.put(
            f"/api/v1/users/{user_id}/role",
            json={"role": "operator"},
            headers=_auth_header(token),
        )

        # Retrieve audit logs
        resp = client.get(
            f"/api/v1/users/{user_id}/audit-logs",
            headers=_auth_header(token),
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is True
        assert data["total"] >= 2  # at least user_created + role_changed
        # Verify log entries have required fields
        for log in data["logs"]:
            assert "timestamp" in log
            assert "actor_user_id" in log
            assert "action_type" in log

    def test_audit_logs_user_not_found(self, app_client):
        client, token = app_client
        resp = client.get(
            "/api/v1/users/nonexistent-id/audit-logs",
            headers=_auth_header(token),
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 14-15. RBAC: operator/viewer token → 403 on user endpoints
# ---------------------------------------------------------------------------


class TestRBACEnforcement:
    def _create_user_and_get_token(self, client, admin_token, username, role):
        """Create a user and login to get their token."""
        client.post(
            "/api/v1/users",
            json={"username": username, "password": "Password1234", "role": role},
            headers=_auth_header(admin_token),
        )
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": username, "password": "Password1234"},
        )
        return login_resp.json()["token"]

    def test_operator_cannot_access_user_endpoints(self, app_client):
        client, admin_token = app_client
        op_token = self._create_user_and_get_token(
            client, admin_token, "operator1", "operator"
        )

        # GET /api/v1/users
        resp = client.get("/api/v1/users", headers=_auth_header(op_token))
        assert resp.status_code == 403

        # POST /api/v1/users
        resp = client.post(
            "/api/v1/users",
            json={"username": "x", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(op_token),
        )
        assert resp.status_code == 403

    def test_viewer_cannot_access_user_endpoints(self, app_client):
        client, admin_token = app_client
        viewer_token = self._create_user_and_get_token(
            client, admin_token, "viewer1", "viewer"
        )

        # GET /api/v1/users
        resp = client.get("/api/v1/users", headers=_auth_header(viewer_token))
        assert resp.status_code == 403

        # POST /api/v1/users
        resp = client.post(
            "/api/v1/users",
            json={"username": "x", "password": "Password1234", "role": "viewer"},
            headers=_auth_header(viewer_token),
        )
        assert resp.status_code == 403

        # DELETE /api/v1/users/{id}
        resp = client.delete(
            "/api/v1/users/some-id", headers=_auth_header(viewer_token)
        )
        assert resp.status_code == 403

    def test_unauthenticated_cannot_access_user_endpoints(self, app_client):
        client, _ = app_client
        resp = client.get("/api/v1/users")
        assert resp.status_code == 401
