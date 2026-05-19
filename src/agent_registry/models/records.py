"""Record models for Agent Registry storage.

Defines AgentRecord, GroupRecord, CoworkRecord,
and supporting types (GroupingCriteria, AgentPermissions, ParticipantEntry).
"""

from datetime import UTC, datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

from agent_registry.models.agent import AgentCard
from agent_registry.models.messages import AgentLoad, TopicAssignment


class AgentPermissions(BaseModel):
    """Per-agent permission flags controlling collaboration capabilities."""

    allow_create_cowork: bool = True


class GroupingCriteria(BaseModel):
    """Criteria used to compute multicast group membership.

    Agents sharing the same sorted skill tags and MAC address are placed
    in the same multicast group.
    """

    skill_tags: list[str]
    mac: str


class AgentRecord(BaseModel):
    """Internal storage record for a registered agent."""

    registration_id: str
    card: AgentCard
    topics: TopicAssignment
    group_ids: list[str] = []
    last_seen: datetime = Field(default_factory=lambda: datetime.now(UTC))
    registered_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    ttl: int = 30000  # ms
    permissions: AgentPermissions = Field(default_factory=AgentPermissions)
    load: Optional[AgentLoad] = None


class GroupRecord(BaseModel):
    """Internal storage record for a multicast group."""

    group_id: str
    topic: str
    criteria: GroupingCriteria
    members: list[str] = []  # list of agent_ids


class ParticipantEntry(BaseModel):
    """A single participant in a cowork session."""

    agent_id: str
    joined_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CoworkRecord(BaseModel):
    """Internal storage record for an active collaboration session.

    Unified model covering both discussion-style (open topic) and
    task-style (structured multi-agent task) collaboration.
    The `mode` field distinguishes the two.
    """

    cowork_id: str
    topic: str
    mode: Literal["discussion", "task"] = "discussion"
    creator_id: str
    name: str
    description: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    max_participants: Optional[int] = None
    ttl: Optional[int] = None
    participants: list[ParticipantEntry] = []
