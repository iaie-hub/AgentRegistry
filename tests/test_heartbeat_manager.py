"""Tests for HeartbeatManager."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent_registry.core.heartbeat_manager import HeartbeatManager
from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.agent import AgentCard, AgentSkill
from agent_registry.models.config import HeartbeatConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import AgentLoad, TopicAssignment
from agent_registry.models.records import AgentRecord


@pytest.fixture
def storage():
    return InMemoryStorage()


@pytest.fixture
def mq():
    mock = AsyncMock()
    mock.subscribe = AsyncMock()
    mock.publish = AsyncMock()
    return mock


@pytest.fixture
def config():
    return HeartbeatConfig(ttl=5000, check_interval=1000, cleanup_delay=10000)


@pytest.fixture
def heartbeat_manager(mq, storage, config):
    return HeartbeatManager(mq=mq, storage=storage, config=config)


def _make_agent_card(agent_id: str = "agent-1") -> AgentCard:
    return AgentCard(
        name="Test Agent",
        description="A test agent",
        version="1.0.0",
        url=f"nats://a2a.agent.unicast.{agent_id}",
        agent_id=agent_id,
        mac="AA:BB:CC:DD:EE:01",
        transport="mq",
        status="online",
        skills=[
            AgentSkill(
                id=f"{agent_id}-skill",
                name="Test Skill",
                description="A test skill",
                tags=["test"],
            )
        ],
    )


def _make_agent_record(agent_id: str = "agent-1", **kwargs) -> AgentRecord:
    card = _make_agent_card(agent_id)
    defaults = dict(
        registration_id=f"reg-{agent_id}",
        card=card,
        topics=TopicAssignment(
            unicast=f"a2a.agent.unicast.{agent_id}",
            multicast=[f"a2a.agent.group.grp-test"],
            broadcast="a2a.agent.broadcast.all",
        ),
        group_ids=["grp-test"],
        last_seen=datetime.now(UTC),
        registered_at=datetime.now(UTC),
        ttl=30000,
    )
    defaults.update(kwargs)
    return AgentRecord(**defaults)


# ------------------------------------------------------------------
# handle_heartbeat tests
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_handle_heartbeat_updates_last_seen(heartbeat_manager, storage):
    """Heartbeat updates the agent's last_seen timestamp."""
    record = _make_agent_record()
    old_time = datetime.now(UTC) - timedelta(seconds=60)
    record.last_seen = old_time
    await storage.put_agent("agent-1", record)

    envelope = RegistryEnvelope(
        source="agent-1",
        action="heartbeat",
        resource_type="agent",
        payload={"agent_id": "agent-1", "status": "online"},
    )

    await heartbeat_manager.handle_heartbeat(envelope)

    updated = await storage.get_agent("agent-1")
    assert updated.last_seen > old_time


@pytest.mark.asyncio
async def test_handle_heartbeat_updates_status(heartbeat_manager, storage):
    """Heartbeat updates the agent's status."""
    record = _make_agent_record()
    record.card.status = "online"
    await storage.put_agent("agent-1", record)

    envelope = RegistryEnvelope(
        source="agent-1",
        action="heartbeat",
        resource_type="agent",
        payload={"agent_id": "agent-1", "status": "busy"},
    )

    await heartbeat_manager.handle_heartbeat(envelope)

    updated = await storage.get_agent("agent-1")
    assert updated.card.status == "busy"


@pytest.mark.asyncio
async def test_handle_heartbeat_updates_load(heartbeat_manager, storage):
    """Heartbeat stores load information on the agent record."""
    record = _make_agent_record()
    await storage.put_agent("agent-1", record)

    envelope = RegistryEnvelope(
        source="agent-1",
        action="heartbeat",
        resource_type="agent",
        payload={
            "agent_id": "agent-1",
            "status": "busy",
            "load": {"cpu": 0.75, "memory": 0.5, "active_task_count": 3},
        },
    )

    await heartbeat_manager.handle_heartbeat(envelope)

    updated = await storage.get_agent("agent-1")
    assert updated.load is not None
    assert updated.load.cpu == 0.75
    assert updated.load.memory == 0.5
    assert updated.load.active_task_count == 3


@pytest.mark.asyncio
async def test_handle_heartbeat_ignores_unknown_agent(heartbeat_manager, storage):
    """Heartbeat for an unregistered agent is silently ignored."""
    envelope = RegistryEnvelope(
        source="unknown-agent",
        action="heartbeat",
        resource_type="agent",
        payload={"agent_id": "unknown-agent", "status": "online"},
    )

    await heartbeat_manager.handle_heartbeat(envelope)

    assert await storage.get_agent("unknown-agent") is None


@pytest.mark.asyncio
async def test_handle_heartbeat_ignores_missing_agent_id(heartbeat_manager, storage):
    """Heartbeat without agent_id is silently ignored."""
    envelope = RegistryEnvelope(
        source="agent-1",
        action="heartbeat",
        resource_type="agent",
        payload={"status": "online"},
    )

    # Should not raise
    await heartbeat_manager.handle_heartbeat(envelope)


# ------------------------------------------------------------------
# Health check tests
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_health_check_marks_agent_offline(heartbeat_manager, storage, mq):
    """Agent exceeding TTL is marked offline and offline event is broadcast."""
    record = _make_agent_record()
    record.last_seen = datetime.now(UTC) - timedelta(milliseconds=6000)
    record.card.status = "online"
    await storage.put_agent("agent-1", record)

    await heartbeat_manager._run_health_check()

    updated = await storage.get_agent("agent-1")
    assert updated.card.status == "offline"
    mq.publish.assert_called_once()
    call_args = mq.publish.call_args
    assert call_args[0][0] == "registry.agent.event.offline"


@pytest.mark.asyncio
async def test_health_check_removes_stale_agent(heartbeat_manager, storage, mq):
    """Agent offline beyond cleanup_delay is removed from storage."""
    record = _make_agent_record()
    record.last_seen = datetime.now(UTC) - timedelta(milliseconds=11000)
    record.card.status = "offline"
    await storage.put_agent("agent-1", record)

    # Set up a group so we can verify group cleanup
    from agent_registry.models.records import GroupRecord, GroupingCriteria

    group = GroupRecord(
        group_id="grp-test",
        topic="a2a.agent.group.grp-test",
        criteria=GroupingCriteria(skill_tags=["test"], mac="AA:BB:CC:DD:EE:01"),
        members=["agent-1"],
    )
    await storage.put_group("grp-test", group)

    await heartbeat_manager._run_health_check()

    assert await storage.get_agent("agent-1") is None
    # Verify agent was removed from group
    updated_group = await storage.get_group("grp-test")
    assert "agent-1" not in updated_group.members


@pytest.mark.asyncio
async def test_health_check_does_not_affect_healthy_agent(heartbeat_manager, storage, mq):
    """Agent within TTL is not marked offline."""
    record = _make_agent_record()
    record.last_seen = datetime.now(UTC) - timedelta(milliseconds=2000)
    record.card.status = "online"
    await storage.put_agent("agent-1", record)

    await heartbeat_manager._run_health_check()

    updated = await storage.get_agent("agent-1")
    assert updated.card.status == "online"
    mq.publish.assert_not_called()


# ------------------------------------------------------------------
# Start/stop tests
# ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_start_subscribes_to_heartbeat(heartbeat_manager, mq):
    """start() subscribes to registry.agent.heartbeat."""
    await heartbeat_manager.start()

    mq.subscribe.assert_called_once_with(
        "registry.agent.heartbeat", heartbeat_manager._on_heartbeat
    )

    # Clean up
    await heartbeat_manager.stop()


@pytest.mark.asyncio
async def test_stop_cancels_health_check_task(heartbeat_manager, mq):
    """stop() cancels the background health check task."""
    await heartbeat_manager.start()
    assert heartbeat_manager._check_task is not None

    await heartbeat_manager.stop()
    assert heartbeat_manager._check_task is None
