"""In-memory storage layer for Agent Registry.

Provides thread-safe async storage for AgentRecords, GroupRecords,
DiscussionRecords, and CoworkRecords using asyncio Lock.
"""

import asyncio
from typing import Optional

from agent_registry.models.agent import AgentStatus
from agent_registry.models.records import (
    AgentRecord,
    CoworkRecord,
    DiscussionRecord,
    GroupRecord,
    ParticipantEntry,
)


class InMemoryStorage:
    """Thread-safe in-memory storage for agent records and group records.

    All public methods acquire an asyncio Lock to ensure safe concurrent
    access from multiple async tasks.
    """

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._agents: dict[str, AgentRecord] = {}  # keyed by agent_id
        self._groups: dict[str, GroupRecord] = {}  # keyed by group_id
        self._discussions: dict[str, DiscussionRecord] = {}  # keyed by discussion_id
        self._coworks: dict[str, CoworkRecord] = {}  # keyed by task_id

    # -----------------------------------------------------------------------
    # Agent CRUD
    # -----------------------------------------------------------------------

    async def put_agent(self, agent_id: str, record: AgentRecord) -> None:
        """Store or update an agent record."""
        async with self._lock:
            self._agents[agent_id] = record

    async def get_agent(self, agent_id: str) -> Optional[AgentRecord]:
        """Retrieve an agent record by ID, or None if not found."""
        async with self._lock:
            return self._agents.get(agent_id)

    async def remove_agent(self, agent_id: str) -> Optional[AgentRecord]:
        """Remove and return an agent record, or None if not found."""
        async with self._lock:
            return self._agents.pop(agent_id, None)

    async def list_agents(self) -> list[AgentRecord]:
        """Return all stored agent records."""
        async with self._lock:
            return list(self._agents.values())

    # -----------------------------------------------------------------------
    # Agent Filtering
    # -----------------------------------------------------------------------

    async def filter_agents(
        self,
        skills: Optional[list[str]] = None,
        status: Optional[AgentStatus] = None,
        mac: Optional[str] = None,
    ) -> list[AgentRecord]:
        """Filter agents by skill tags, status, and/or MAC address.

        Filters are combined with AND logic — all specified criteria must match.
        If no filters are provided, returns all agents.

        For skill filtering, AND logic is applied: the agent must possess ALL
        specified skill tags across its skills list.
        """
        async with self._lock:
            results: list[AgentRecord] = []
            for record in self._agents.values():
                # Status filter
                if status is not None and record.card.status != status:
                    continue

                # MAC filter
                if mac is not None and record.card.mac != mac:
                    continue

                # Skills filter (AND logic: agent must have ALL specified tags)
                if skills is not None:
                    # Collect all tags from the agent's skills
                    agent_tags: set[str] = set()
                    for skill in record.card.skills:
                        agent_tags.update(skill.tags)
                    # Check that all filter skills are present
                    if not set(skills).issubset(agent_tags):
                        continue

                results.append(record)
            return results

    # -----------------------------------------------------------------------
    # Group CRUD
    # -----------------------------------------------------------------------

    async def put_group(self, group_id: str, record: GroupRecord) -> None:
        """Store or update a group record."""
        async with self._lock:
            self._groups[group_id] = record

    async def get_group(self, group_id: str) -> Optional[GroupRecord]:
        """Retrieve a group record by ID, or None if not found."""
        async with self._lock:
            return self._groups.get(group_id)

    async def remove_group(self, group_id: str) -> Optional[GroupRecord]:
        """Remove and return a group record, or None if not found."""
        async with self._lock:
            return self._groups.pop(group_id, None)

    # -----------------------------------------------------------------------
    # Group Membership
    # -----------------------------------------------------------------------

    async def add_member_to_group(self, group_id: str, agent_id: str) -> None:
        """Add an agent to a group's member list.

        No-op if the group does not exist or the agent is already a member.
        """
        async with self._lock:
            group = self._groups.get(group_id)
            if group is not None and agent_id not in group.members:
                group.members.append(agent_id)

    async def remove_member_from_group(self, group_id: str, agent_id: str) -> None:
        """Remove an agent from a group's member list.

        No-op if the group does not exist or the agent is not a member.
        """
        async with self._lock:
            group = self._groups.get(group_id)
            if group is not None and agent_id in group.members:
                group.members.remove(agent_id)

    # -----------------------------------------------------------------------
    # Discussion CRUD
    # -----------------------------------------------------------------------

    async def put_discussion(
        self, discussion_id: str, record: DiscussionRecord
    ) -> None:
        """Store or update a discussion record."""
        async with self._lock:
            self._discussions[discussion_id] = record

    async def get_discussion(
        self, discussion_id: str
    ) -> Optional[DiscussionRecord]:
        """Retrieve a discussion record by ID, or None if not found."""
        async with self._lock:
            return self._discussions.get(discussion_id)

    async def remove_discussion(
        self, discussion_id: str
    ) -> Optional[DiscussionRecord]:
        """Remove and return a discussion record, or None if not found."""
        async with self._lock:
            return self._discussions.pop(discussion_id, None)

    async def list_discussions(self) -> list[DiscussionRecord]:
        """Return all stored discussion records."""
        async with self._lock:
            return list(self._discussions.values())

    async def add_discussion_participant(
        self, discussion_id: str, agent_id: str
    ) -> bool:
        """Add a participant to a discussion if not already present.

        Returns True if the participant was added, False if the discussion
        does not exist or the agent is already a participant.
        """
        async with self._lock:
            record = self._discussions.get(discussion_id)
            if record is None:
                return False
            if any(p.agent_id == agent_id for p in record.participants):
                return False
            record.participants.append(ParticipantEntry(agent_id=agent_id))
            return True

    # -----------------------------------------------------------------------
    # Cowork CRUD
    # -----------------------------------------------------------------------

    async def put_cowork(self, task_id: str, record: CoworkRecord) -> None:
        """Store or update a cowork record."""
        async with self._lock:
            self._coworks[task_id] = record

    async def get_cowork(self, task_id: str) -> Optional[CoworkRecord]:
        """Retrieve a cowork record by ID, or None if not found."""
        async with self._lock:
            return self._coworks.get(task_id)

    async def remove_cowork(self, task_id: str) -> Optional[CoworkRecord]:
        """Remove and return a cowork record, or None if not found."""
        async with self._lock:
            return self._coworks.pop(task_id, None)

    async def list_coworks(self) -> list[CoworkRecord]:
        """Return all stored cowork records."""
        async with self._lock:
            return list(self._coworks.values())

    async def add_cowork_participant(
        self, task_id: str, agent_id: str
    ) -> bool:
        """Add a participant to a cowork if not already present.

        Returns True if the participant was added, False if the cowork
        does not exist or the agent is already a participant.
        """
        async with self._lock:
            record = self._coworks.get(task_id)
            if record is None:
                return False
            if any(p.agent_id == agent_id for p in record.participants):
                return False
            record.participants.append(ParticipantEntry(agent_id=agent_id))
            return True
