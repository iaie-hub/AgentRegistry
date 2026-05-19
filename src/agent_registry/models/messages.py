"""Request/response payload models for all Registry MQ messages.

Defines payloads for: registration, heartbeat, deregistration, discovery,
events, discussion, cowork, and the HeartbeatMessage convenience model.
"""

from datetime import UTC, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from agent_registry.models.agent import (
    AgentCapabilities,
    AgentSkill,
    AgentStatus,
    TransportType,
)


# ---------------------------------------------------------------------------
# Topic Assignment
# ---------------------------------------------------------------------------


class TopicAssignment(BaseModel):
    """Topic set assigned to an agent upon registration."""

    unicast: str
    multicast: list[str]
    broadcast: str

    @model_validator(mode="after")
    def _validate_non_empty(self) -> "TopicAssignment":
        if not self.unicast or not self.unicast.strip():
            raise ValueError("unicast must be a non-empty string")
        if not self.broadcast or not self.broadcast.strip():
            raise ValueError("broadcast must be a non-empty string")
        return self


# ---------------------------------------------------------------------------
# Agent Registration
# ---------------------------------------------------------------------------


class AgentRegisterPayload(BaseModel):
    """registry.agent.register request payload — mirrors AgentCard fields."""

    # A2A standard fields
    name: str
    description: str
    version: str = "1.0.0"
    url: str
    capabilities: AgentCapabilities = AgentCapabilities()
    skills: list[AgentSkill] = []
    defaultInputModes: list[str] = ["text/plain"]
    defaultOutputModes: list[str] = ["text/plain"]
    securitySchemes: Optional[dict[str, Any]] = None
    authentication: Optional[dict[str, Any]] = None
    icon: Optional[str] = None

    # Registry extension fields
    agent_id: str
    mac: str
    transport: TransportType = "mq"
    endpoint: Optional[str] = None
    status: AgentStatus = "online"


class AgentRegisterResponse(BaseModel):
    """registry.agent.register response payload."""

    success: bool
    registration_id: Optional[str] = None
    agent_id: Optional[str] = None  # effective agent_id after suffix assignment
    topics: Optional[TopicAssignment] = None
    ttl: int = 30000
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Agent Heartbeat
# ---------------------------------------------------------------------------


class AgentLoad(BaseModel):
    """Agent resource utilization metrics."""

    cpu: float = 0.0
    memory: float = 0.0
    active_task_count: int = 0


class AgentHeartbeatPayload(BaseModel):
    """registry.agent.heartbeat message payload."""

    agent_id: str
    status: AgentStatus
    load: Optional[AgentLoad] = None


# ---------------------------------------------------------------------------
# Agent Deregistration
# ---------------------------------------------------------------------------


class AgentDeregisterPayload(BaseModel):
    """registry.agent.deregister request payload."""

    agent_id: str
    reason: Optional[str] = None


class AgentDeregisterResponse(BaseModel):
    """registry.agent.deregister response payload."""

    success: bool
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Agent Discovery
# ---------------------------------------------------------------------------


class AgentDiscoverPayload(BaseModel):
    """registry.agent.discover request payload."""

    filter_skills: Optional[list[str]] = None
    filter_status: Optional[AgentStatus] = None
    filter_mac: Optional[str] = None


class AgentDiscoverResponse(BaseModel):
    """registry.agent.discover response payload."""

    agents: list = []  # list of AgentRecord dicts (defined in records.py)
    total: int = 0


# ---------------------------------------------------------------------------
# Agent Events
# ---------------------------------------------------------------------------


class AgentEventPayload(BaseModel):
    """registry.agent.event.* event payload."""

    agent_id: str
    event: Literal["online", "offline"]
    topics: Optional[TopicAssignment] = None
    reason: Optional[str] = None


# ---------------------------------------------------------------------------
# Collaboration - Discussion
# ---------------------------------------------------------------------------


class DiscussionCreatePayload(BaseModel):
    """registry.discussion.create request payload."""

    topic_name: str
    description: str
    tags: list[str] = []
    max_participants: Optional[int] = None
    ttl: Optional[int] = None


class DiscussionCreateResponse(BaseModel):
    """registry.discussion.create response payload."""

    success: bool
    discussion_id: Optional[str] = None
    topic: Optional[str] = None
    error: Optional[str] = None


class DiscussionGetResponse(BaseModel):
    """registry.discussion.get / GET /discussions/{id} response payload."""

    success: bool
    discussion: Optional[dict[str, Any]] = None  # serialized DiscussionRecord
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Collaboration - Cowork
# ---------------------------------------------------------------------------


class CoworkCreatePayload(BaseModel):
    """registry.cowork.create request payload."""

    task_name: str
    description: str
    required_skills: list[str]
    max_participants: Optional[int] = None
    ttl: Optional[int] = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class CoworkCreateResponse(BaseModel):
    """registry.cowork.create response payload."""

    success: bool
    task_id: Optional[str] = None
    topic: Optional[str] = None
    error: Optional[str] = None


class CoworkGetResponse(BaseModel):
    """registry.cowork.get / GET /coworks/{id} response payload."""

    success: bool
    cowork: Optional[dict[str, Any]] = None  # serialized CoworkRecord
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Message Send (Console → Agent via topic)
# ---------------------------------------------------------------------------


class MessageSendRequest(BaseModel):
    """POST /messages/send request payload.

    Publishes a message to one or more a2a topics (fire-and-forget).
    The caller is responsible for receiving replies via WebSocket (future).
    """

    topics: list[str]
    content: str | dict[str, Any]
    source: str = "registry-console"
    timeout: float = 10.0


class TopicSendResult(BaseModel):
    """Delivery result for a single topic in a MessageSendRequest."""

    topic: str
    success: bool
    error: Optional[str] = None
    code: Optional[str] = None


class MessageSendResponse(BaseModel):
    """POST /messages/send response payload."""

    results: list[TopicSendResult]


# ---------------------------------------------------------------------------
# HeartbeatMessage (convenience model with validation)
# ---------------------------------------------------------------------------


class HeartbeatMessage(BaseModel):
    """Validated heartbeat message with agent_id and status checks."""

    agent_id: str
    status: AgentStatus
    load: Optional[AgentLoad] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _validate_fields(self) -> "HeartbeatMessage":
        if not self.agent_id or not self.agent_id.strip():
            raise ValueError("agent_id must be a non-empty string")
        return self
