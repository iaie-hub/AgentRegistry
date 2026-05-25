"""Core agent data models for the Agent Registry.

Defines AgentCard (A2A protocol + Registry extensions), AgentSkill,
AgentCapabilities, and associated literal types.
"""

from datetime import UTC, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator


AgentStatus = Literal["online", "idle", "busy", "offline"]
TransportType = Literal["mq", "http"]


class AgentSkill(BaseModel):
    """A2A skill definition describing a single agent capability."""

    id: str
    name: str
    description: str
    tags: list[str] = []
    examples: list[str] = []
    inputModes: list[str] = ["text/plain"]
    outputModes: list[str] = ["text/plain"]


class AgentCapabilities(BaseModel):
    """A2A capability flags indicating supported interaction modes."""

    streaming: bool = False
    pushNotifications: bool = False
    longRunningOperations: bool = False
    stateTransitionHistory: bool = False


class AgentCard(BaseModel):
    """A2A Agent Card — the standardized self-description manifest.

    Combines A2A standard fields with Registry extension fields for
    internal lifecycle management.
    """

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
    ip: str = ""
    transport: TransportType = "mq"
    endpoint: Optional[str] = None
    status: AgentStatus = "online"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="after")
    def _validate_fields(self) -> "AgentCard":
        """Validate non-empty strings and transport/endpoint constraints."""
        # Validate required non-empty string fields
        non_empty_fields = {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "url": self.url,
            "agent_id": self.agent_id,
            "mac": self.mac,
        }
        for field_name, value in non_empty_fields.items():
            if not value or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")

        # Validate transport/endpoint constraints
        if self.transport == "http":
            if not self.endpoint or not self.endpoint.strip():
                raise ValueError(
                    "endpoint must be a valid URL when transport is 'http'"
                )
            if not (
                self.endpoint.startswith("http://")
                or self.endpoint.startswith("https://")
            ):
                raise ValueError(
                    "endpoint must start with http:// or https:// "
                    "when transport is 'http'"
                )

        return self
