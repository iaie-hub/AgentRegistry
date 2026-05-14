"""Tests for InMemoryStorage."""

import asyncio
from datetime import datetime

import pytest

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.agent import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
)
from agent_registry.models.messages import TopicAssignment
from agent_registry.models.records import (
    AgentRecord,
    CotaskRecord,
    DiscussionRecord,
    GroupRecord,
    GroupingCriteria,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


def _make_agent_card(
    agent_id: str = "agent-1",
    mac: str = "AA:BB:CC:DD:EE:01",
    status: str = "online",
    skill_tags: list[list[str]] | None = None,
) -> AgentCard:
    skills = []
    if skill_tags:
        for i, tags in enumerate(skill_tags):
            skills.append(
                AgentSkill(
                    id=f"{agent_id}-skill-{i}",
                    name=f"Skill {i}",
                    description=f"Skill {i} description",
                    tags=tags,
                )
            )
    return AgentCard(
        name=f"Agent {agent_id}",
        description="Test agent",
        version="1.0.0",
        url=f"nats://a2a.agent.unicast.{agent_id}",
        capabilities=AgentCapabilities(),
        skills=skills,
        agent_id=agent_id,
        mac=mac,
        transport="mq",
        status=status,
    )


def _make_agent_record(
    agent_id: str = "agent-1",
    mac: str = "AA:BB:CC:DD:EE:01",
    status: str = "online",
    skill_tags: list[list[str]] | None = None,
) -> AgentRecord:
    card = _make_agent_card(agent_id, mac, status, skill_tags)
    return AgentRecord(
        registration_id=f"reg-{agent_id}",
        card=card,
        topics=TopicAssignment(
            unicast=f"a2a.agent.unicast.{agent_id}",
            multicast=[f"a2a.agent.group.grp-test"],
            broadcast="a2a.agent.broadcast.all",
        ),
        group_ids=["grp-test"],
        ttl=30000,
    )


# ---------------------------------------------------------------------------
# Agent CRUD Tests
# ---------------------------------------------------------------------------


class TestAgentCRUD:
    async def test_put_and_get_agent(self, storage: InMemoryStorage):
        record = _make_agent_record("agent-1")
        await storage.put_agent("agent-1", record)
        result = await storage.get_agent("agent-1")
        assert result is not None
        assert result.card.agent_id == "agent-1"

    async def test_get_nonexistent_agent_returns_none(self, storage: InMemoryStorage):
        result = await storage.get_agent("nonexistent")
        assert result is None

    async def test_put_agent_overwrites_existing(self, storage: InMemoryStorage):
        record1 = _make_agent_record("agent-1", status="online")
        record2 = _make_agent_record("agent-1", status="busy")
        await storage.put_agent("agent-1", record1)
        await storage.put_agent("agent-1", record2)
        result = await storage.get_agent("agent-1")
        assert result is not None
        assert result.card.status == "busy"

    async def test_remove_agent(self, storage: InMemoryStorage):
        record = _make_agent_record("agent-1")
        await storage.put_agent("agent-1", record)
        removed = await storage.remove_agent("agent-1")
        assert removed is not None
        assert removed.card.agent_id == "agent-1"
        # Verify it's gone
        assert await storage.get_agent("agent-1") is None

    async def test_remove_nonexistent_agent_returns_none(
        self, storage: InMemoryStorage
    ):
        result = await storage.remove_agent("nonexistent")
        assert result is None

    async def test_list_agents_empty(self, storage: InMemoryStorage):
        result = await storage.list_agents()
        assert result == []

    async def test_list_agents_multiple(self, storage: InMemoryStorage):
        await storage.put_agent("a1", _make_agent_record("a1"))
        await storage.put_agent("a2", _make_agent_record("a2"))
        result = await storage.list_agents()
        assert len(result) == 2
        ids = {r.card.agent_id for r in result}
        assert ids == {"a1", "a2"}


# ---------------------------------------------------------------------------
# Agent Filtering Tests
# ---------------------------------------------------------------------------


class TestAgentFiltering:
    async def test_filter_no_criteria_returns_all(self, storage: InMemoryStorage):
        await storage.put_agent("a1", _make_agent_record("a1"))
        await storage.put_agent("a2", _make_agent_record("a2"))
        result = await storage.filter_agents()
        assert len(result) == 2

    async def test_filter_by_status(self, storage: InMemoryStorage):
        await storage.put_agent("a1", _make_agent_record("a1", status="online"))
        await storage.put_agent("a2", _make_agent_record("a2", status="busy"))
        await storage.put_agent("a3", _make_agent_record("a3", status="online"))
        result = await storage.filter_agents(status="online")
        assert len(result) == 2
        assert all(r.card.status == "online" for r in result)

    async def test_filter_by_mac(self, storage: InMemoryStorage):
        await storage.put_agent(
            "a1", _make_agent_record("a1", mac="AA:BB:CC:DD:EE:01")
        )
        await storage.put_agent(
            "a2", _make_agent_record("a2", mac="AA:BB:CC:DD:EE:02")
        )
        result = await storage.filter_agents(mac="AA:BB:CC:DD:EE:01")
        assert len(result) == 1
        assert result[0].card.agent_id == "a1"

    async def test_filter_by_skills_and_logic(self, storage: InMemoryStorage):
        # Agent with vm and network tags
        await storage.put_agent(
            "a1",
            _make_agent_record("a1", skill_tags=[["vm", "network"]]),
        )
        # Agent with only vm tag
        await storage.put_agent(
            "a2",
            _make_agent_record("a2", skill_tags=[["vm"]]),
        )
        # Filter for agents with both vm AND network
        result = await storage.filter_agents(skills=["vm", "network"])
        assert len(result) == 1
        assert result[0].card.agent_id == "a1"

    async def test_filter_by_skills_across_multiple_skills(
        self, storage: InMemoryStorage
    ):
        # Agent with tags spread across multiple skills
        await storage.put_agent(
            "a1",
            _make_agent_record("a1", skill_tags=[["vm"], ["network"]]),
        )
        # Filter for both vm AND network — should match since tags are aggregated
        result = await storage.filter_agents(skills=["vm", "network"])
        assert len(result) == 1
        assert result[0].card.agent_id == "a1"

    async def test_filter_combined_status_and_skills(self, storage: InMemoryStorage):
        await storage.put_agent(
            "a1",
            _make_agent_record("a1", status="online", skill_tags=[["vm", "network"]]),
        )
        await storage.put_agent(
            "a2",
            _make_agent_record("a2", status="busy", skill_tags=[["vm", "network"]]),
        )
        # Filter: online AND has vm skill
        result = await storage.filter_agents(skills=["vm"], status="online")
        assert len(result) == 1
        assert result[0].card.agent_id == "a1"

    async def test_filter_no_match(self, storage: InMemoryStorage):
        await storage.put_agent("a1", _make_agent_record("a1", status="online"))
        result = await storage.filter_agents(status="offline")
        assert result == []


# ---------------------------------------------------------------------------
# Group CRUD Tests
# ---------------------------------------------------------------------------


class TestGroupCRUD:
    async def test_put_and_get_group(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
            members=[],
        )
        await storage.put_group("grp-1", group)
        result = await storage.get_group("grp-1")
        assert result is not None
        assert result.group_id == "grp-1"

    async def test_get_nonexistent_group_returns_none(self, storage: InMemoryStorage):
        result = await storage.get_group("nonexistent")
        assert result is None

    async def test_remove_group(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
        )
        await storage.put_group("grp-1", group)
        removed = await storage.remove_group("grp-1")
        assert removed is not None
        assert await storage.get_group("grp-1") is None

    async def test_remove_nonexistent_group_returns_none(
        self, storage: InMemoryStorage
    ):
        result = await storage.remove_group("nonexistent")
        assert result is None


# ---------------------------------------------------------------------------
# Group Membership Tests
# ---------------------------------------------------------------------------


class TestGroupMembership:
    async def test_add_member_to_group(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
            members=[],
        )
        await storage.put_group("grp-1", group)
        await storage.add_member_to_group("grp-1", "agent-1")
        result = await storage.get_group("grp-1")
        assert result is not None
        assert "agent-1" in result.members

    async def test_add_duplicate_member_is_noop(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
            members=["agent-1"],
        )
        await storage.put_group("grp-1", group)
        await storage.add_member_to_group("grp-1", "agent-1")
        result = await storage.get_group("grp-1")
        assert result is not None
        assert result.members.count("agent-1") == 1

    async def test_add_member_to_nonexistent_group_is_noop(
        self, storage: InMemoryStorage
    ):
        # Should not raise
        await storage.add_member_to_group("nonexistent", "agent-1")

    async def test_remove_member_from_group(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
            members=["agent-1", "agent-2"],
        )
        await storage.put_group("grp-1", group)
        await storage.remove_member_from_group("grp-1", "agent-1")
        result = await storage.get_group("grp-1")
        assert result is not None
        assert "agent-1" not in result.members
        assert "agent-2" in result.members

    async def test_remove_nonexistent_member_is_noop(self, storage: InMemoryStorage):
        group = GroupRecord(
            group_id="grp-1",
            topic="a2a.agent.group.grp-1",
            criteria=GroupingCriteria(skill_tags=["vm"], mac="AA:BB:CC:DD:EE:01"),
            members=["agent-1"],
        )
        await storage.put_group("grp-1", group)
        await storage.remove_member_from_group("grp-1", "agent-99")
        result = await storage.get_group("grp-1")
        assert result is not None
        assert result.members == ["agent-1"]

    async def test_remove_member_from_nonexistent_group_is_noop(
        self, storage: InMemoryStorage
    ):
        # Should not raise
        await storage.remove_member_from_group("nonexistent", "agent-1")


# ---------------------------------------------------------------------------
# Discussion CRUD Tests
# ---------------------------------------------------------------------------


class TestDiscussionCRUD:
    async def test_put_and_get_discussion(self, storage: InMemoryStorage):
        record = DiscussionRecord(
            discussion_id="disc-1",
            topic="a2a.discussion.disc-1",
            creator_id="agent-1",
            topic_name="Test Discussion",
            description="A test discussion",
            tags=["test"],
        )
        await storage.put_discussion("disc-1", record)
        result = await storage.get_discussion("disc-1")
        assert result is not None
        assert result.discussion_id == "disc-1"
        assert result.topic_name == "Test Discussion"

    async def test_get_nonexistent_discussion_returns_none(
        self, storage: InMemoryStorage
    ):
        result = await storage.get_discussion("nonexistent")
        assert result is None

    async def test_remove_discussion(self, storage: InMemoryStorage):
        record = DiscussionRecord(
            discussion_id="disc-1",
            topic="a2a.discussion.disc-1",
            creator_id="agent-1",
            topic_name="Test",
            description="Test",
        )
        await storage.put_discussion("disc-1", record)
        removed = await storage.remove_discussion("disc-1")
        assert removed is not None
        assert await storage.get_discussion("disc-1") is None

    async def test_remove_nonexistent_discussion_returns_none(
        self, storage: InMemoryStorage
    ):
        result = await storage.remove_discussion("nonexistent")
        assert result is None

    async def test_list_discussions(self, storage: InMemoryStorage):
        for i in range(3):
            record = DiscussionRecord(
                discussion_id=f"disc-{i}",
                topic=f"a2a.discussion.disc-{i}",
                creator_id="agent-1",
                topic_name=f"Discussion {i}",
                description=f"Description {i}",
            )
            await storage.put_discussion(f"disc-{i}", record)
        result = await storage.list_discussions()
        assert len(result) == 3

    async def test_list_discussions_empty(self, storage: InMemoryStorage):
        result = await storage.list_discussions()
        assert result == []


# ---------------------------------------------------------------------------
# Cotask CRUD Tests
# ---------------------------------------------------------------------------


class TestCotaskCRUD:
    async def test_put_and_get_cotask(self, storage: InMemoryStorage):
        record = CotaskRecord(
            task_id="task-1",
            topic="a2a.cotask.task-1",
            creator_id="agent-1",
            task_name="Test Task",
            description="A test cotask",
            required_skills=["vm", "network"],
        )
        await storage.put_cotask("task-1", record)
        result = await storage.get_cotask("task-1")
        assert result is not None
        assert result.task_id == "task-1"
        assert result.required_skills == ["vm", "network"]

    async def test_get_nonexistent_cotask_returns_none(self, storage: InMemoryStorage):
        result = await storage.get_cotask("nonexistent")
        assert result is None

    async def test_remove_cotask(self, storage: InMemoryStorage):
        record = CotaskRecord(
            task_id="task-1",
            topic="a2a.cotask.task-1",
            creator_id="agent-1",
            task_name="Test",
            description="Test",
        )
        await storage.put_cotask("task-1", record)
        removed = await storage.remove_cotask("task-1")
        assert removed is not None
        assert await storage.get_cotask("task-1") is None

    async def test_remove_nonexistent_cotask_returns_none(
        self, storage: InMemoryStorage
    ):
        result = await storage.remove_cotask("nonexistent")
        assert result is None

    async def test_list_cotasks(self, storage: InMemoryStorage):
        for i in range(3):
            record = CotaskRecord(
                task_id=f"task-{i}",
                topic=f"a2a.cotask.task-{i}",
                creator_id="agent-1",
                task_name=f"Task {i}",
                description=f"Description {i}",
            )
            await storage.put_cotask(f"task-{i}", record)
        result = await storage.list_cotasks()
        assert len(result) == 3

    async def test_list_cotasks_empty(self, storage: InMemoryStorage):
        result = await storage.list_cotasks()
        assert result == []


# ---------------------------------------------------------------------------
# Thread Safety Test
# ---------------------------------------------------------------------------


class TestConcurrency:
    async def test_concurrent_agent_writes(self, storage: InMemoryStorage):
        """Verify that concurrent writes don't corrupt state."""

        async def write_agent(i: int) -> None:
            record = _make_agent_record(f"agent-{i}")
            await storage.put_agent(f"agent-{i}", record)

        await asyncio.gather(*[write_agent(i) for i in range(50)])
        result = await storage.list_agents()
        assert len(result) == 50
