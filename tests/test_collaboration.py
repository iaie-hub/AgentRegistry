"""Tests for CollaborationManager."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from agent_registry.core.collaboration import CollaborationManager
from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.agent import AgentCapabilities, AgentCard
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import TopicAssignment
from agent_registry.models.records import AgentPermissions, AgentRecord


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def mock_mq() -> AsyncMock:
    mq = AsyncMock()
    mq.subscribe = AsyncMock()
    mq.publish = AsyncMock()
    return mq


@pytest.fixture
async def manager(mock_mq: AsyncMock, storage: InMemoryStorage) -> CollaborationManager:
    # Register "agent-1" by default in memory storage to satisfy registration checks
    record = _make_agent_record("agent-1")
    await storage.put_agent("agent-1", record)
    return CollaborationManager(mq=mock_mq, storage=storage)


def _make_envelope(
    source: str = "agent-1",
    action: str = "create",
    resource_type: str = "discussion",
    payload: dict | None = None,
) -> RegistryEnvelope:
    return RegistryEnvelope(
        source=source,
        action=action,
        resource_type=resource_type,
        payload=payload or {},
    )


def _make_agent_record(
    agent_id: str = "agent-1",
    allow_discussion: bool = True,
    allow_cowork: bool = True,
) -> AgentRecord:
    card = AgentCard(
        name=f"Agent {agent_id}",
        description="Test agent",
        version="1.0.0",
        url=f"nats://a2a.agent.unicast.{agent_id}",
        capabilities=AgentCapabilities(),
        skills=[],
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
        permissions=AgentPermissions(
            allow_create_discussion=allow_discussion,
            allow_create_cowork=allow_cowork,
        ),
    )


# ---------------------------------------------------------------------------
# Start / Subscription Tests
# ---------------------------------------------------------------------------


class TestStart:
    async def test_start_subscribes_to_all_subjects(
        self, manager: CollaborationManager, mock_mq: AsyncMock
    ):
        await manager.start()
        # 4 discussion management + 4 cowork management + 2 data-plane wildcards = 10
        assert mock_mq.subscribe.call_count == 10
        subjects = [call.args[0] for call in mock_mq.subscribe.call_args_list]
        assert "registry.discussion.create" in subjects
        assert "registry.discussion.close" in subjects
        assert "registry.discussion.list" in subjects
        assert "registry.discussion.get" in subjects
        assert "registry.cowork.create" in subjects
        assert "registry.cowork.close" in subjects
        assert "registry.cowork.list" in subjects
        assert "registry.cowork.get" in subjects
        assert "a2a.discussion.*" in subjects
        assert "a2a.cowork.*" in subjects


# ---------------------------------------------------------------------------
# Discussion Create Tests
# ---------------------------------------------------------------------------


class TestDiscussionCreate:
    async def test_create_discussion_success(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        envelope = _make_envelope(
            source="agent-1",
            payload={
                "topic_name": "Model Deployment",
                "description": "Discuss deployment strategies",
                "tags": ["model", "deployment"],
            },
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is True
        assert response.discussion_id is not None
        assert response.discussion_id.startswith("disc-")
        assert response.topic == f"a2a.discussion.{response.discussion_id}"

        # Verify stored in storage
        stored = await storage.get_discussion(response.discussion_id)
        assert stored is not None
        assert stored.topic_name == "Model Deployment"
        assert stored.creator_id == "agent-1"
        assert stored.tags == ["model", "deployment"]

    async def test_create_discussion_missing_topic_name(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(
            payload={"description": "Some description"},
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is False
        assert "topic_name" in response.error

    async def test_create_discussion_missing_description(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(
            payload={"topic_name": "Some topic"},
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is False
        assert "description" in response.error

    async def test_create_discussion_permission_denied(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        # Register agent with discussion permission disabled
        record = _make_agent_record("agent-1", allow_discussion=False)
        await storage.put_agent("agent-1", record)

        envelope = _make_envelope(
            source="agent-1",
            payload={
                "topic_name": "Test",
                "description": "Test discussion",
            },
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is False
        assert "PERMISSION_DENIED" in response.error

    async def test_create_discussion_unregistered_agent_rejected(
        self, manager: CollaborationManager
    ):
        """Unregistered agents (no record in storage) are rejected."""
        envelope = _make_envelope(
            source="unknown-agent",
            payload={
                "topic_name": "Open Discussion",
                "description": "Anyone can start",
            },
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is False
        assert "AGENT_NOT_REGISTERED" in response.error

    async def test_create_discussion_default_empty_tags(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        envelope = _make_envelope(
            payload={
                "topic_name": "No Tags",
                "description": "Discussion without tags",
            },
        )
        response = await manager.handle_discussion_create(envelope)
        assert response.success is True
        stored = await storage.get_discussion(response.discussion_id)
        assert stored.tags == []


# ---------------------------------------------------------------------------
# Discussion Close Tests
# ---------------------------------------------------------------------------


class TestDiscussionClose:
    async def test_close_discussion_success(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        # First create a discussion
        envelope = _make_envelope(
            payload={
                "topic_name": "To Close",
                "description": "Will be closed",
            },
        )
        create_resp = await manager.handle_discussion_create(envelope)
        assert create_resp.success is True

        # Now close it
        close_envelope = _make_envelope(
            payload={"discussion_id": create_resp.discussion_id},
        )
        close_resp = await manager.handle_discussion_close(close_envelope)
        assert close_resp.success is True
        assert close_resp.discussion_id == create_resp.discussion_id

        # Verify removed from storage
        assert await storage.get_discussion(create_resp.discussion_id) is None

    async def test_close_nonexistent_discussion(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(
            payload={"discussion_id": "nonexistent"},
        )
        response = await manager.handle_discussion_close(envelope)
        assert response.success is False
        assert "not found" in response.error

    async def test_close_discussion_missing_id(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(payload={})
        response = await manager.handle_discussion_close(envelope)
        assert response.success is False
        assert "discussion_id is required" in response.error


# ---------------------------------------------------------------------------
# Discussion List Tests
# ---------------------------------------------------------------------------


class TestDiscussionList:
    async def test_list_discussions_empty(self, manager: CollaborationManager):
        envelope = _make_envelope()
        response = await manager.handle_discussion_list(envelope)
        assert response["discussions"] == []
        assert response["total"] == 0

    async def test_list_discussions_multiple(
        self, manager: CollaborationManager
    ):
        # Create multiple discussions
        for i in range(3):
            envelope = _make_envelope(
                payload={
                    "topic_name": f"Discussion {i}",
                    "description": f"Description {i}",
                },
            )
            await manager.handle_discussion_create(envelope)

        list_envelope = _make_envelope()
        response = await manager.handle_discussion_list(list_envelope)
        assert response["total"] == 3
        assert len(response["discussions"]) == 3


# ---------------------------------------------------------------------------
# Cowork Create Tests
# ---------------------------------------------------------------------------


class TestCoworkCreate:
    async def test_create_cowork_success(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        envelope = _make_envelope(
            source="agent-1",
            action="create",
            resource_type="cowork",
            payload={
                "task_name": "Full Stack Deploy",
                "description": "Deploy model end-to-end",
                "required_skills": ["vm", "model", "monitor"],
            },
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is True
        assert response.task_id is not None
        assert response.task_id.startswith("task-")
        assert response.topic == f"a2a.cowork.{response.task_id}"

        # Verify stored
        stored = await storage.get_cowork(response.task_id)
        assert stored is not None
        assert stored.task_name == "Full Stack Deploy"
        assert stored.creator_id == "agent-1"
        assert stored.required_skills == ["vm", "model", "monitor"]

    async def test_create_cowork_missing_task_name(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(
            payload={"description": "Some description"},
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is False
        assert "task_name" in response.error

    async def test_create_cowork_missing_description(
        self, manager: CollaborationManager
    ):
        envelope = _make_envelope(
            payload={"task_name": "Some task"},
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is False
        assert "description" in response.error

    async def test_create_cowork_permission_denied(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        # Register agent with cowork permission disabled
        record = _make_agent_record("agent-1", allow_cowork=False)
        await storage.put_agent("agent-1", record)

        envelope = _make_envelope(
            source="agent-1",
            payload={
                "task_name": "Test Task",
                "description": "Test cowork",
                "required_skills": ["vm"],
            },
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is False
        assert "PERMISSION_DENIED" in response.error

    async def test_create_cowork_unregistered_agent_rejected(
        self, manager: CollaborationManager
    ):
        """Unregistered agents (no record in storage) are rejected."""
        envelope = _make_envelope(
            source="unknown-agent",
            payload={
                "task_name": "Open Task",
                "description": "Anyone can start",
                "required_skills": [],
            },
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is False
        assert "AGENT_NOT_REGISTERED" in response.error

    async def test_create_cowork_default_empty_required_skills(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        envelope = _make_envelope(
            payload={
                "task_name": "No Skills",
                "description": "Task without required skills",
            },
        )
        response = await manager.handle_cowork_create(envelope)
        assert response.success is True
        stored = await storage.get_cowork(response.task_id)
        assert stored.required_skills == []


# ---------------------------------------------------------------------------
# Cowork Close Tests
# ---------------------------------------------------------------------------


class TestCoworkClose:
    async def test_close_cowork_success(
        self, manager: CollaborationManager, storage: InMemoryStorage
    ):
        # First create a cowork
        envelope = _make_envelope(
            payload={
                "task_name": "To Close",
                "description": "Will be closed",
                "required_skills": ["vm"],
            },
        )
        create_resp = await manager.handle_cowork_create(envelope)
        assert create_resp.success is True

        # Now close it
        close_envelope = _make_envelope(
            payload={"task_id": create_resp.task_id},
        )
        close_resp = await manager.handle_cowork_close(close_envelope)
        assert close_resp.success is True
        assert close_resp.task_id == create_resp.task_id

        # Verify removed from storage
        assert await storage.get_cowork(create_resp.task_id) is None

    async def test_close_nonexistent_cowork(self, manager: CollaborationManager):
        envelope = _make_envelope(
            payload={"task_id": "nonexistent"},
        )
        response = await manager.handle_cowork_close(envelope)
        assert response.success is False
        assert "not found" in response.error

    async def test_close_cowork_missing_id(self, manager: CollaborationManager):
        envelope = _make_envelope(payload={})
        response = await manager.handle_cowork_close(envelope)
        assert response.success is False
        assert "task_id is required" in response.error


# ---------------------------------------------------------------------------
# Cowork List Tests
# ---------------------------------------------------------------------------


class TestCoworkList:
    async def test_list_coworks_empty(self, manager: CollaborationManager):
        envelope = _make_envelope()
        response = await manager.handle_cowork_list(envelope)
        assert response["coworks"] == []
        assert response["total"] == 0

    async def test_list_coworks_multiple(self, manager: CollaborationManager):
        # Create multiple coworks
        for i in range(3):
            envelope = _make_envelope(
                payload={
                    "task_name": f"Task {i}",
                    "description": f"Description {i}",
                    "required_skills": ["vm"],
                },
            )
            await manager.handle_cowork_create(envelope)

        list_envelope = _make_envelope()
        response = await manager.handle_cowork_list(list_envelope)
        assert response["total"] == 3
        assert len(response["coworks"]) == 3


# ---------------------------------------------------------------------------
# MQ Message Handler Tests
# ---------------------------------------------------------------------------


class TestMQHandlers:
    async def test_on_discussion_create_replies(
        self, manager: CollaborationManager, mock_mq: AsyncMock
    ):
        envelope = RegistryEnvelope(
            source="agent-1",
            action="create",
            resource_type="discussion",
            payload={
                "topic_name": "Test",
                "description": "Test discussion",
            },
        )
        msg = MagicMock()
        msg.data = envelope.model_dump_json().encode()
        msg.reply = "_INBOX.reply123"

        await manager._on_discussion_create(msg)

        # publish is called twice: once for the broadcast, once for the reply
        assert mock_mq.publish.call_count == 2
        # The last call must be the reply to the inbox
        last_call_args = mock_mq.publish.call_args
        assert last_call_args.args[0] == "_INBOX.reply123"

    async def test_on_cowork_create_replies(
        self, manager: CollaborationManager, mock_mq: AsyncMock
    ):
        envelope = RegistryEnvelope(
            source="agent-1",
            action="create",
            resource_type="cowork",
            payload={
                "task_name": "Test",
                "description": "Test cowork",
                "required_skills": ["vm"],
            },
        )
        msg = MagicMock()
        msg.data = envelope.model_dump_json().encode()
        msg.reply = "_INBOX.reply456"

        await manager._on_cowork_create(msg)

        # publish is called twice: once for the broadcast, once for the reply
        assert mock_mq.publish.call_count == 2
        # The last call must be the reply to the inbox
        last_call_args = mock_mq.publish.call_args
        assert last_call_args.args[0] == "_INBOX.reply456"

    async def test_on_message_no_reply_subject(
        self, manager: CollaborationManager, mock_mq: AsyncMock
    ):
        """When msg.reply is falsy and no reply_to in envelope, only the broadcast is published."""
        envelope = RegistryEnvelope(
            source="agent-1",
            action="create",
            resource_type="discussion",
            payload={
                "topic_name": "Test",
                "description": "Test discussion",
            },
        )
        msg = MagicMock()
        msg.data = envelope.model_dump_json().encode()
        msg.reply = None

        await manager._on_discussion_create(msg)

        # Only the broadcast publish is called; no reply publish
        mock_mq.publish.assert_called_once()
        call_args = mock_mq.publish.call_args
        assert call_args.args[0] == "a2a.agent.broadcast.all"
