"""Tests for Agent REST API routes."""

import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from agent_registry.api.app import create_app
from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.agent import AgentCapabilities, AgentCard, AgentSkill
from agent_registry.models.config import ApiConfig
from agent_registry.models.messages import TopicAssignment
from agent_registry.models.records import AgentRecord


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_api_config() -> ApiConfig:
    return ApiConfig(
        enabled=True,
        host="127.0.0.1",
        port=8000,
        prefix="/api/v1",
        cors_origins=["*"],
    )


def _make_agent_record(agent_id: str = "agent-1") -> AgentRecord:
    card = AgentCard(
        name=f"Agent {agent_id}",
        description="Test agent",
        version="1.0.0",
        url=f"nats://a2a.agent.unicast.{agent_id}",
        capabilities=AgentCapabilities(),
        skills=[
            AgentSkill(
                id=f"{agent_id}-skill-1",
                name="Skill 1",
                description="Test skill",
                tags=["vm", "network"],
            )
        ],
        agent_id=agent_id,
        mac="AA:BB:CC:DD:EE:01",
        transport="mq",
        status="online",
    )
    return AgentRecord(
        registration_id=f"reg-{agent_id}",
        card=card,
        topics=TopicAssignment(
            unicast=f"a2a.agent.unicast.{agent_id}",
            multicast=["a2a.agent.group.grp-test"],
            broadcast="a2a.agent.broadcast.all",
        ),
        group_ids=["grp-test"],
        ttl=30000,
    )


@pytest.fixture
def mock_mq() -> AsyncMock:
    mq = AsyncMock()
    # new_inbox is a sync method — return a plain string, not a coroutine
    mq.new_inbox = lambda: "_INBOX.test"
    # Default: return a valid envelope response
    mq.request = AsyncMock(
        return_value=json.dumps(
            {
                "message_id": "resp-1",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "register_response",
                "resource_type": "agent",
                "payload": {"success": True, "registration_id": "reg-123"},
            }
        ).encode()
    )
    mq.publish = AsyncMock()
    return mq


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def client(mock_mq: AsyncMock, storage: InMemoryStorage) -> TestClient:
    config = _make_api_config()
    app = create_app(config, mq=mock_mq, storage=storage)
    return TestClient(app)


@pytest.fixture
def client_no_mq(storage: InMemoryStorage) -> TestClient:
    """Client with MQ set to None (unavailable)."""
    config = _make_api_config()
    app = create_app(config, mq=None, storage=storage)
    return TestClient(app)


# ---------------------------------------------------------------------------
# POST /api/v1/agents/register
# ---------------------------------------------------------------------------


class TestRegisterAgent:
    def test_register_success(self, client: TestClient, mock_mq: AsyncMock):
        body = {
            "name": "Test Agent",
            "description": "A test agent",
            "version": "1.0.0",
            "url": "nats://test",
            "agent_id": "test-agent",
            "mac": "AA:BB:CC:DD:EE:01",
        }
        response = client.post("/api/v1/agents/register", json=body)
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["registration_id"] == "reg-123"
        mock_mq.request.assert_called_once()

    def test_register_mq_unavailable(self, client_no_mq: TestClient):
        body = {"agent_id": "test-agent", "name": "Test"}
        response = client_no_mq.post("/api/v1/agents/register", json=body)
        assert response.status_code == 503
        data = response.json()["detail"]
        assert data["code"] == "MQ_UNAVAILABLE"

    def test_register_mq_timeout(self, client: TestClient, mock_mq: AsyncMock):
        mock_mq.request.side_effect = TimeoutError("timed out")
        body = {"agent_id": "test-agent", "name": "Test"}
        response = client.post("/api/v1/agents/register", json=body)
        assert response.status_code == 408
        data = response.json()["detail"]
        assert data["code"] == "TIMEOUT"

    def test_register_mq_exception(self, client: TestClient, mock_mq: AsyncMock):
        mock_mq.request.side_effect = ConnectionError("connection lost")
        body = {"agent_id": "test-agent", "name": "Test"}
        response = client.post("/api/v1/agents/register", json=body)
        assert response.status_code == 503
        data = response.json()["detail"]
        assert data["code"] == "MQ_UNAVAILABLE"


# ---------------------------------------------------------------------------
# POST /api/v1/agents/heartbeat
# ---------------------------------------------------------------------------


class TestHeartbeat:
    def test_heartbeat_success(self, client: TestClient, mock_mq: AsyncMock):
        body = {"agent_id": "test-agent", "status": "online"}
        response = client.post("/api/v1/agents/heartbeat", json=body)
        assert response.status_code == 200
        assert response.json() == {"success": True}
        mock_mq.publish.assert_called_once()

    def test_heartbeat_mq_unavailable(self, client_no_mq: TestClient):
        body = {"agent_id": "test-agent", "status": "online"}
        response = client_no_mq.post("/api/v1/agents/heartbeat", json=body)
        assert response.status_code == 503
        data = response.json()["detail"]
        assert data["code"] == "MQ_UNAVAILABLE"

    def test_heartbeat_publish_failure(
        self, client: TestClient, mock_mq: AsyncMock
    ):
        mock_mq.publish.side_effect = ConnectionError("connection lost")
        body = {"agent_id": "test-agent", "status": "online"}
        response = client.post("/api/v1/agents/heartbeat", json=body)
        assert response.status_code == 503
        data = response.json()["detail"]
        assert data["code"] == "MQ_UNAVAILABLE"


# ---------------------------------------------------------------------------
# POST /api/v1/agents/deregister
# ---------------------------------------------------------------------------


class TestDeregisterAgent:
    def test_deregister_success(self, client: TestClient, mock_mq: AsyncMock):
        mock_mq.request.return_value = json.dumps(
            {
                "message_id": "resp-2",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "deregister_response",
                "resource_type": "agent",
                "payload": {"success": True},
            }
        ).encode()
        body = {"agent_id": "test-agent", "reason": "shutdown"}
        response = client.post("/api/v1/agents/deregister", json=body)
        assert response.status_code == 200
        assert response.json()["success"] is True

    def test_deregister_mq_unavailable(self, client_no_mq: TestClient):
        body = {"agent_id": "test-agent"}
        response = client_no_mq.post("/api/v1/agents/deregister", json=body)
        assert response.status_code == 503
        data = response.json()["detail"]
        assert data["code"] == "MQ_UNAVAILABLE"


# ---------------------------------------------------------------------------
# GET /api/v1/agents
# ---------------------------------------------------------------------------


class TestDiscoverAgents:
    def test_discover_no_filters(self, client: TestClient, mock_mq: AsyncMock):
        mock_mq.request.return_value = json.dumps(
            {
                "message_id": "resp-3",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "discover_response",
                "resource_type": "agent",
                "payload": {"agents": [], "total": 0},
            }
        ).encode()
        response = client.get("/api/v1/agents")
        assert response.status_code == 200
        data = response.json()
        assert data["agents"] == []
        assert data["total"] == 0

    def test_discover_with_skills_filter(
        self, client: TestClient, mock_mq: AsyncMock
    ):
        mock_mq.request.return_value = json.dumps(
            {
                "message_id": "resp-4",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "discover_response",
                "resource_type": "agent",
                "payload": {"agents": [{"agent_id": "a1"}], "total": 1},
            }
        ).encode()
        response = client.get("/api/v1/agents?skills=vm,network")
        assert response.status_code == 200
        # Verify the MQ request was called with correct payload
        call_args = mock_mq.request.call_args
        sent_data = json.loads(call_args[0][1])
        assert sent_data["payload"]["filter_skills"] == ["vm", "network"]

    def test_discover_with_status_filter(
        self, client: TestClient, mock_mq: AsyncMock
    ):
        mock_mq.request.return_value = json.dumps(
            {
                "message_id": "resp-5",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "discover_response",
                "resource_type": "agent",
                "payload": {"agents": [], "total": 0},
            }
        ).encode()
        response = client.get("/api/v1/agents?status=online")
        assert response.status_code == 200
        call_args = mock_mq.request.call_args
        sent_data = json.loads(call_args[0][1])
        assert sent_data["payload"]["filter_status"] == "online"

    def test_discover_with_mac_filter(
        self, client: TestClient, mock_mq: AsyncMock
    ):
        mock_mq.request.return_value = json.dumps(
            {
                "message_id": "resp-6",
                "timestamp": "2026-01-01T00:00:00Z",
                "source": "registry-01",
                "action": "discover_response",
                "resource_type": "agent",
                "payload": {"agents": [], "total": 0},
            }
        ).encode()
        response = client.get("/api/v1/agents?mac=AA:BB:CC:DD:EE:01")
        assert response.status_code == 200
        call_args = mock_mq.request.call_args
        sent_data = json.loads(call_args[0][1])
        assert sent_data["payload"]["filter_mac"] == "AA:BB:CC:DD:EE:01"

    def test_discover_mq_unavailable(self, client_no_mq: TestClient):
        response = client_no_mq.get("/api/v1/agents")
        assert response.status_code == 503


# ---------------------------------------------------------------------------
# GET /api/v1/agents/{agent_id}
# ---------------------------------------------------------------------------


class TestGetAgent:
    async def test_get_agent_found(
        self, client: TestClient, storage: InMemoryStorage
    ):
        record = _make_agent_record("agent-1")
        await storage.put_agent("agent-1", record)
        response = client.get("/api/v1/agents/agent-1")
        assert response.status_code == 200
        data = response.json()
        assert data["card"]["agent_id"] == "agent-1"
        assert data["registration_id"] == "reg-agent-1"

    def test_get_agent_not_found(self, client: TestClient):
        response = client.get("/api/v1/agents/nonexistent")
        assert response.status_code == 404
        data = response.json()["detail"]
        assert data["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# PATCH /api/v1/agents/{agent_id}/permissions
# ---------------------------------------------------------------------------


class TestUpdatePermissions:
    async def test_update_permissions_success(
        self, client: TestClient, storage: InMemoryStorage
    ):
        record = _make_agent_record("agent-1")
        await storage.put_agent("agent-1", record)
        body = {
            "allow_create_discussion": False,
            "allow_create_cotask": True,
        }
        response = client.patch(
            "/api/v1/agents/agent-1/permissions", json=body
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["permissions"]["allow_create_discussion"] is False
        assert data["permissions"]["allow_create_cotask"] is True

        # Verify persisted in storage
        updated = await storage.get_agent("agent-1")
        assert updated is not None
        assert updated.permissions.allow_create_discussion is False

    async def test_update_permissions_partial(
        self, client: TestClient, storage: InMemoryStorage
    ):
        record = _make_agent_record("agent-1")
        await storage.put_agent("agent-1", record)
        # Only update one field
        body = {"allow_create_cotask": False}
        response = client.patch(
            "/api/v1/agents/agent-1/permissions", json=body
        )
        assert response.status_code == 200
        data = response.json()
        assert data["permissions"]["allow_create_discussion"] is True
        assert data["permissions"]["allow_create_cotask"] is False

    def test_update_permissions_agent_not_found(self, client: TestClient):
        body = {"allow_create_discussion": False}
        response = client.patch(
            "/api/v1/agents/nonexistent/permissions", json=body
        )
        assert response.status_code == 404
        data = response.json()["detail"]
        assert data["code"] == "NOT_FOUND"
