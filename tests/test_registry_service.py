"""Tests for RegistryService."""

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
from unittest.mock import AsyncMock
import uuid

import pytest

from agent_registry.core.registry_service import RegistryService
from agent_registry.core.storage import InMemoryStorage
from agent_registry.core.topic_allocator import TopicAllocator
from agent_registry.models.agent import AgentCapabilities, AgentCard, AgentSkill
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import AgentRegisterResponse
from agent_registry.mq.adapter import MQAdapter, Subscription


# ---------------------------------------------------------------------------
# Mocks
# ---------------------------------------------------------------------------


class FakeSubscription(Subscription):
    async def unsubscribe(self) -> None:
        pass

    async def drain(self) -> None:
        pass


class FakeMQAdapter(MQAdapter):
    """Fake MQ adapter that records published messages and subscriptions."""

    def __init__(self) -> None:
        self.published: list[tuple[str, bytes]] = []
        self.subscriptions: dict[str, Callable] = {}

    async def connect(self, config: Any) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def publish(self, subject: str, data: bytes) -> None:
        self.published.append((subject, data))

    async def subscribe(self, subject: str, handler: Callable) -> Subscription:
        self.subscriptions[subject] = handler
        return FakeSubscription()

    async def request(self, subject: str, data: bytes, timeout: float = 5.0) -> bytes:
        return b"{}"

    def new_inbox(self) -> str:
        return f"_INBOX.{uuid.uuid4().hex}"


@dataclass
class FakeMsg:
    """Simulates a NATS message with .data and .reply attributes."""

    data: bytes
    reply: Optional[str] = None


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_card_payload(
    agent_id: str = "test-agent",
    mac: str = "AA:BB:CC:DD:EE:01",
    skill_tags: list[list[str]] | None = None,
) -> dict[str, Any]:
    skills = []
    if skill_tags:
        for i, tags in enumerate(skill_tags):
            skills.append(
                {
                    "id": f"{agent_id}-skill-{i}",
                    "name": f"Skill {i}",
                    "description": f"Skill {i} description",
                    "tags": tags,
                }
            )
    return {
        "name": f"Agent {agent_id}",
        "description": "Test agent",
        "version": "1.0.0",
        "url": f"nats://a2a.agent.unicast.{agent_id}",
        "capabilities": {"streaming": False},
        "skills": skills,
        "agent_id": agent_id,
        "mac": mac,
        "transport": "mq",
        "status": "online",
    }


def _make_register_envelope(
    agent_id: str = "test-agent",
    mac: str = "AA:BB:CC:DD:EE:01",
    skill_tags: list[list[str]] | None = None,
) -> RegistryEnvelope:
    return RegistryEnvelope(
        source=agent_id,
        action="register",
        resource_type="agent",
        payload=_make_card_payload(agent_id, mac, skill_tags),
    )


@pytest.fixture
def mq() -> FakeMQAdapter:
    return FakeMQAdapter()


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def topic_allocator() -> TopicAllocator:
    return TopicAllocator()


@pytest.fixture
def service(
    mq: FakeMQAdapter, storage: InMemoryStorage, topic_allocator: TopicAllocator
) -> RegistryService:
    return RegistryService(mq=mq, storage=storage, topic_allocator=topic_allocator)


# ---------------------------------------------------------------------------
# Start / Subscribe Tests
# ---------------------------------------------------------------------------


class TestStart:
    async def test_start_subscribes_to_all_subjects(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        await service.start()
        assert "registry.agent.register" in mq.subscriptions
        assert "registry.agent.deregister" in mq.subscriptions
        assert "registry.agent.discover" in mq.subscriptions


# ---------------------------------------------------------------------------
# Registration Tests
# ---------------------------------------------------------------------------


class TestHandleRegister:
    async def test_new_registration_success(
        self, service: RegistryService, storage: InMemoryStorage, mq: FakeMQAdapter
    ):
        envelope = _make_register_envelope("agent-1", skill_tags=[["vm", "network"]])
        response = await service.handle_register(envelope)

        assert response.success is True
        assert response.registration_id is not None
        assert response.registration_id.startswith("reg-agent-1-")
        assert response.topics is not None
        assigned_id = response.agent_id
        assert assigned_id == "agent-1"
        assert response.topics.unicast == f"a2a.agent.unicast.{assigned_id}"
        assert response.topics.broadcast == "a2a.agent.broadcast.all"
        assert response.ttl == 180000

        # Verify stored
        record = await storage.get_agent(assigned_id)
        assert record is not None
        assert record.card.agent_id == assigned_id

    async def test_new_registration_broadcasts_online_event(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        envelope = _make_register_envelope("agent-1")
        response = await service.handle_register(envelope)
        assigned_id = response.agent_id

        # Should have published an online event
        assert len(mq.published) == 1
        subject, data = mq.published[0]
        assert subject == "registry.agent.event.online"
        event_envelope = json.loads(data)
        assert event_envelope["payload"]["agent_id"] == assigned_id
        assert event_envelope["payload"]["event"] == "online"

    async def test_new_registration_creates_group(
        self, service: RegistryService, storage: InMemoryStorage
    ):
        envelope = _make_register_envelope(
            "agent-1", mac="AA:BB:CC:DD:EE:01", skill_tags=[["vm", "network"]]
        )
        response = await service.handle_register(envelope)
        assigned_id = response.agent_id

        record = await storage.get_agent(assigned_id)
        assert record is not None
        assert len(record.group_ids) == 1

        group = await storage.get_group(record.group_ids[0])
        assert group is not None
        assert assigned_id in group.members

    async def test_idempotent_reregistration(
        self, service: RegistryService, storage: InMemoryStorage, mq: FakeMQAdapter
    ):
        envelope = _make_register_envelope("agent-1", skill_tags=[["vm"]])
        resp1 = await service.handle_register(envelope)
        assert resp1.success is True
        assigned_id = resp1.agent_id

        # Clear published messages
        mq.published.clear()

        # Re-register same agent using assigned_id
        re_envelope = _make_register_envelope(assigned_id, skill_tags=[["vm"]])
        resp2 = await service.handle_register(re_envelope)
        assert resp2.success is True
        assert resp2.registration_id == resp1.registration_id
        assert resp2.agent_id == resp1.agent_id

        # Should NOT broadcast online event for re-registration
        online_events = [
            (s, d)
            for s, d in mq.published
            if s == "registry.agent.event.online"
        ]
        assert len(online_events) == 0

    async def test_registration_conflict_different_mac(
        self, service: RegistryService
    ):
        envelope = _make_register_envelope("agent-1", mac="AA:BB:CC:DD:EE:01")
        resp1 = await service.handle_register(envelope)
        assert resp1.success is True

        # Re-register same agent using a different MAC address
        re_envelope = _make_register_envelope("agent-1", mac="AA:BB:CC:DD:EE:02")
        resp2 = await service.handle_register(re_envelope)
        assert resp2.success is False
        assert resp2.error == "AGENT_ID_CONFLICT"

    async def test_reregistration_with_changed_skills_recomputes_group(
        self, service: RegistryService, storage: InMemoryStorage
    ):
        # First registration with vm skills
        envelope1 = _make_register_envelope(
            "agent-1", mac="AA:BB:CC:DD:EE:01", skill_tags=[["vm"]]
        )
        resp1 = await service.handle_register(envelope1)
        assigned_id = resp1.agent_id
        record1 = await storage.get_agent(assigned_id)
        old_group_id = record1.group_ids[0]

        # Re-register with different skills using assigned_id
        envelope2 = _make_register_envelope(
            assigned_id, mac="AA:BB:CC:DD:EE:01", skill_tags=[["network", "storage"]]
        )
        resp2 = await service.handle_register(envelope2)
        record2 = await storage.get_agent(assigned_id)
        new_group_id = record2.group_ids[0]

        # Group should have changed
        assert old_group_id != new_group_id

        # Old group should not have assigned_id
        old_group = await storage.get_group(old_group_id)
        if old_group:
            assert assigned_id not in old_group.members

        # New group should have assigned_id
        new_group = await storage.get_group(new_group_id)
        assert new_group is not None
        assert assigned_id in new_group.members

    async def test_invalid_agent_card_returns_error(self, service: RegistryService):
        # Missing required fields
        envelope = RegistryEnvelope(
            source="bad-agent",
            action="register",
            resource_type="agent",
            payload={"name": ""},  # Invalid: empty name
        )
        response = await service.handle_register(envelope)
        assert response.success is False
        assert response.error is not None
        assert "Invalid AgentCard" in response.error

    async def test_registration_includes_ttl(self, service: RegistryService):
        envelope = _make_register_envelope("agent-1")
        response = await service.handle_register(envelope)
        assert response.ttl == 180000


# ---------------------------------------------------------------------------
# Deregistration Tests
# ---------------------------------------------------------------------------


class TestHandleDeregister:
    async def test_deregister_existing_agent(
        self, service: RegistryService, storage: InMemoryStorage, mq: FakeMQAdapter
    ):
        # First register
        reg_envelope = _make_register_envelope("agent-1", skill_tags=[["vm"]])
        response = await service.handle_register(reg_envelope)
        assigned_id = response.agent_id
        mq.published.clear()

        # Then deregister
        dereg_envelope = RegistryEnvelope(
            source=assigned_id,
            action="deregister",
            resource_type="agent",
            payload={"agent_id": assigned_id, "reason": "shutdown"},
        )
        response = await service.handle_deregister(dereg_envelope)

        assert response.success is True

        # Agent should be removed
        assert await storage.get_agent(assigned_id) is None

    async def test_deregister_broadcasts_offline_event(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        # Register first
        reg_envelope = _make_register_envelope("agent-1")
        response = await service.handle_register(reg_envelope)
        assigned_id = response.agent_id
        mq.published.clear()

        # Deregister
        dereg_envelope = RegistryEnvelope(
            source=assigned_id,
            action="deregister",
            resource_type="agent",
            payload={"agent_id": assigned_id, "reason": "maintenance"},
        )
        await service.handle_deregister(dereg_envelope)

        # Should broadcast offline event
        assert len(mq.published) == 1
        subject, data = mq.published[0]
        assert subject == "registry.agent.event.offline"
        event_envelope = json.loads(data)
        assert event_envelope["payload"]["agent_id"] == assigned_id
        assert event_envelope["payload"]["event"] == "offline"
        assert event_envelope["payload"]["reason"] == "maintenance"

    async def test_deregister_removes_from_group(
        self, service: RegistryService, storage: InMemoryStorage
    ):
        # Register
        reg_envelope = _make_register_envelope("agent-1", skill_tags=[["vm"]])
        response = await service.handle_register(reg_envelope)
        assigned_id = response.agent_id

        record = await storage.get_agent(assigned_id)
        group_id = record.group_ids[0]

        # Deregister
        dereg_envelope = RegistryEnvelope(
            source=assigned_id,
            action="deregister",
            resource_type="agent",
            payload={"agent_id": assigned_id},
        )
        await service.handle_deregister(dereg_envelope)

        # Group should not have assigned_id
        group = await storage.get_group(group_id)
        if group:
            assert assigned_id not in group.members

    async def test_deregister_nonexistent_agent_returns_error(
        self, service: RegistryService
    ):
        dereg_envelope = RegistryEnvelope(
            source="unknown",
            action="deregister",
            resource_type="agent",
            payload={"agent_id": "nonexistent"},
        )
        response = await service.handle_deregister(dereg_envelope)
        assert response.success is False
        assert "not found" in response.error

    async def test_deregister_missing_agent_id_returns_error(
        self, service: RegistryService
    ):
        dereg_envelope = RegistryEnvelope(
            source="unknown",
            action="deregister",
            resource_type="agent",
            payload={},
        )
        response = await service.handle_deregister(dereg_envelope)
        assert response.success is False
        assert "agent_id is required" in response.error


# ---------------------------------------------------------------------------
# Discovery Tests
# ---------------------------------------------------------------------------


class TestHandleDiscover:
    async def test_discover_all_agents(
        self, service: RegistryService, storage: InMemoryStorage
    ):
        # Register two agents
        await service.handle_register(
            _make_register_envelope("agent-1", skill_tags=[["vm"]])
        )
        await service.handle_register(
            _make_register_envelope("agent-2", skill_tags=[["network"]])
        )

        # Discover all
        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={},
        )
        response = await service.handle_discover(discover_envelope)
        assert response.total == 2
        assert len(response.agents) == 2

    async def test_discover_filter_by_skills(self, service: RegistryService):
        await service.handle_register(
            _make_register_envelope("agent-1", skill_tags=[["vm", "network"]])
        )
        await service.handle_register(
            _make_register_envelope("agent-2", skill_tags=[["storage"]])
        )

        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={"filter_skills": ["vm"]},
        )
        response = await service.handle_discover(discover_envelope)
        assert response.total == 1
        assert response.agents[0]["card"]["agent_id"] == "agent-1"

    async def test_discover_filter_by_status(self, service: RegistryService):
        await service.handle_register(
            _make_register_envelope("agent-1")
        )
        await service.handle_register(
            _make_register_envelope("agent-2")
        )
        # Modify agent-2's status to "busy" in storage
        record2 = await service._storage.get_agent("agent-2")
        assert record2 is not None
        record2.card.status = "busy"
        await service._storage.put_agent("agent-2", record2)

        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={"filter_status": "online"},
        )
        response = await service.handle_discover(discover_envelope)
        # Both agent-1 (online) and agent-2 (busy) should be returned
        assert response.total == 2
        agent_ids = {a["card"]["agent_id"] for a in response.agents}
        assert agent_ids == {"agent-1", "agent-2"}

        # Filter for offline should return nothing
        discover_envelope2 = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={"filter_status": "offline"},
        )
        response2 = await service.handle_discover(discover_envelope2)
        assert response2.total == 0

    async def test_discover_filter_by_mac(self, service: RegistryService):
        await service.handle_register(
            _make_register_envelope("agent-1", mac="AA:BB:CC:DD:EE:01")
        )
        await service.handle_register(
            _make_register_envelope("agent-2", mac="AA:BB:CC:DD:EE:02")
        )

        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={"filter_mac": "AA:BB:CC:DD:EE:01"},
        )
        response = await service.handle_discover(discover_envelope)
        assert response.total == 1
        assert response.agents[0]["card"]["agent_id"] == "agent-1"

    async def test_discover_includes_total_count(self, service: RegistryService):
        for i in range(5):
            await service.handle_register(
                _make_register_envelope(f"agent-{i}")
            )

        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={},
        )
        response = await service.handle_discover(discover_envelope)
        assert response.total == 5


# ---------------------------------------------------------------------------
# NATS Message Handler Tests
# ---------------------------------------------------------------------------


class TestNatsHandlers:
    async def test_on_register_replies_to_msg(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        await service.start()

        envelope = _make_register_envelope("agent-1")
        msg = FakeMsg(
            data=envelope.model_dump_json().encode(),
            reply="_INBOX.reply123",
        )

        handler = mq.subscriptions["registry.agent.register"]
        await handler(msg)

        # Should have published: online event + reply
        reply_msgs = [
            (s, d) for s, d in mq.published if s == "_INBOX.reply123"
        ]
        assert len(reply_msgs) == 1
        reply_data = json.loads(reply_msgs[0][1])
        assert reply_data["payload"]["success"] is True

    async def test_on_deregister_replies_to_msg(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        await service.start()

        # Register first
        reg_envelope = _make_register_envelope("agent-1")
        response = await service.handle_register(reg_envelope)
        assigned_id = response.agent_id
        mq.published.clear()

        # Deregister via handler
        dereg_envelope = RegistryEnvelope(
            source=assigned_id,
            action="deregister",
            resource_type="agent",
            payload={"agent_id": assigned_id},
        )
        msg = FakeMsg(
            data=dereg_envelope.model_dump_json().encode(),
            reply="_INBOX.reply456",
        )

        handler = mq.subscriptions["registry.agent.deregister"]
        await handler(msg)

        reply_msgs = [
            (s, d) for s, d in mq.published if s == "_INBOX.reply456"
        ]
        assert len(reply_msgs) == 1
        reply_data = json.loads(reply_msgs[0][1])
        assert reply_data["payload"]["success"] is True

    async def test_on_discover_replies_to_msg(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        await service.start()

        # Register an agent first
        reg_envelope = _make_register_envelope("agent-1")
        await service.handle_register(reg_envelope)
        mq.published.clear()

        # Discover via handler
        discover_envelope = RegistryEnvelope(
            source="orchestrator",
            action="discover",
            resource_type="agent",
            payload={},
        )
        msg = FakeMsg(
            data=discover_envelope.model_dump_json().encode(),
            reply="_INBOX.reply789",
        )

        handler = mq.subscriptions["registry.agent.discover"]
        await handler(msg)

        reply_msgs = [
            (s, d) for s, d in mq.published if s == "_INBOX.reply789"
        ]
        assert len(reply_msgs) == 1
        reply_data = json.loads(reply_msgs[0][1])
        assert reply_data["payload"]["total"] == 1

    async def test_on_register_no_reply_when_no_reply_subject(
        self, service: RegistryService, mq: FakeMQAdapter
    ):
        await service.start()

        envelope = _make_register_envelope("agent-1")
        msg = FakeMsg(
            data=envelope.model_dump_json().encode(),
            reply=None,  # No reply subject
        )

        handler = mq.subscriptions["registry.agent.register"]
        await handler(msg)

        # Should only have the online event, no reply
        subjects = [s for s, _ in mq.published]
        assert "_INBOX" not in " ".join(subjects)
