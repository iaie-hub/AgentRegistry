"""Data models for Agent Registry."""

from agent_registry.models.agent import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
    AgentStatus,
    TransportType,
)
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import (
    AgentDeregisterPayload,
    AgentDeregisterResponse,
    AgentDiscoverPayload,
    AgentDiscoverResponse,
    AgentEventPayload,
    AgentHeartbeatPayload,
    AgentLoad,
    AgentRegisterPayload,
    AgentRegisterResponse,
    CotaskCreatePayload,
    CotaskCreateResponse,
    DiscussionCreatePayload,
    DiscussionCreateResponse,
    HeartbeatMessage,
    TopicAssignment,
)
from agent_registry.models.records import (
    AgentPermissions,
    AgentRecord,
    CotaskRecord,
    DiscussionRecord,
    GroupingCriteria,
    GroupRecord,
)

__all__ = [
    # agent.py
    "AgentCapabilities",
    "AgentCard",
    "AgentSkill",
    "AgentStatus",
    "TransportType",
    # envelope.py
    "RegistryEnvelope",
    # messages.py
    "AgentDeregisterPayload",
    "AgentDeregisterResponse",
    "AgentDiscoverPayload",
    "AgentDiscoverResponse",
    "AgentEventPayload",
    "AgentHeartbeatPayload",
    "AgentLoad",
    "AgentRegisterPayload",
    "AgentRegisterResponse",
    "CotaskCreatePayload",
    "CotaskCreateResponse",
    "DiscussionCreatePayload",
    "DiscussionCreateResponse",
    "HeartbeatMessage",
    "TopicAssignment",
    # records.py
    "AgentPermissions",
    "AgentRecord",
    "CotaskRecord",
    "DiscussionRecord",
    "GroupingCriteria",
    "GroupRecord",
]
