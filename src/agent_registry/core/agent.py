"""Agent service for REST API operations.

Encapsulates the business logic behind the agent-related REST endpoints:
MQ-proxied operations (register, heartbeat, deregister, discover) and
direct-storage operations (get, update permissions).

This layer sits between the HTTP route handlers and the underlying MQ /
storage backends, keeping routes free of protocol and persistence details.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.records import AgentRecord
from agent_registry.mq.adapter import MQAdapter


class MQUnavailableError(Exception):
    """Raised when the MQ backend is not connected."""


class MQTimeoutError(Exception):
    """Raised when an MQ request-reply times out."""


class AgentNotFoundError(Exception):
    """Raised when an agent_id does not exist in storage."""

    def __init__(self, agent_id: str) -> None:
        super().__init__(f"Agent '{agent_id}' not found")
        self.agent_id = agent_id


class AgentService:
    """Handles REST-layer agent operations via MQ and storage.

    MQ operations (register, heartbeat, deregister, discover) wrap the
    payload in a RegistryEnvelope and delegate to the MQ adapter.
    Storage operations (get, update_permissions) access InMemoryStorage
    directly without an MQ round-trip.
    """

    _MQ_TIMEOUT = 5.0  # seconds

    def __init__(
        self,
        mq: MQAdapter,
        storage: InMemoryStorage,
        topics_config=None,
    ) -> None:
        self._mq = mq
        self._storage = storage
        self._topics = topics_config  # TopicsConfig | None

    # -----------------------------------------------------------------------
    # Internal helpers
    # -----------------------------------------------------------------------

    def _subject(self, default: str, attr: str) -> str:
        """Return the configured subject or fall back to *default*."""
        if self._topics and hasattr(self._topics, attr):
            return getattr(self._topics, attr)
        return default

    async def _mq_request(self, subject: str, payload: dict) -> dict:
        """Wrap *payload* in a RegistryEnvelope, send request-reply, return response payload.

        Raises:
            MQUnavailableError: MQ backend is None or connection fails.
            MQTimeoutError: No reply received within the timeout window.
        """
        inbox = self._mq.new_inbox()
        envelope = RegistryEnvelope(
            source="rest-gateway",
            message_type="req",
            action=subject.split(".")[-1],
            resource_type="agent",
            payload=payload,
            reply_to=inbox,
        )
        try:
            response_bytes = await self._mq.request(
                subject,
                envelope.model_dump_json().encode(),
                timeout=self._MQ_TIMEOUT,
                reply_to=inbox,
            )
        except TimeoutError as exc:
            raise MQTimeoutError("MQ request timed out") from exc
        except Exception as exc:
            raise MQUnavailableError(f"MQ unavailable: {exc}") from exc

        response_envelope = json.loads(response_bytes)
        return response_envelope.get("payload", {})

    async def _mq_publish(self, subject: str, action: str, payload: dict) -> None:
        """Wrap *payload* in a RegistryEnvelope and fire-and-forget publish.

        Raises:
            MQUnavailableError: MQ backend is None or publish fails.
        """
        envelope = RegistryEnvelope(
            source="rest-gateway",
            message_type="req",
            action=action,
            resource_type="agent",
            payload=payload,
        )
        try:
            await self._mq.publish(subject, envelope.model_dump_json().encode())
        except Exception as exc:
            raise MQUnavailableError(f"MQ unavailable: {exc}") from exc

    # -----------------------------------------------------------------------
    # MQ-proxied operations
    # -----------------------------------------------------------------------

    async def register(self, body: dict) -> dict:
        """Forward an agent registration payload to the registry via MQ.

        Args:
            body: Raw AgentCard dict from the HTTP request body.

        Returns:
            Response payload dict from the registry core.
        """
        subject = self._subject("registry.agent.register", "agent_register")
        return await self._mq_request(subject, body)

    async def heartbeat(self, body: dict) -> None:
        """Publish an agent heartbeat to MQ (fire-and-forget).

        Args:
            body: Heartbeat payload dict (agent_id, status, load).
        """
        subject = self._subject("registry.agent.heartbeat", "agent_heartbeat")
        await self._mq_publish(subject, "heartbeat", body)

    async def deregister(self, body: dict) -> dict:
        """Forward an agent deregistration payload to the registry via MQ.

        Args:
            body: Deregister payload dict (agent_id, reason).

        Returns:
            Response payload dict from the registry core.
        """
        subject = self._subject("registry.agent.deregister", "agent_deregister")
        return await self._mq_request(subject, body)

    async def discover(
        self,
        skills: Optional[str] = None,
        status: Optional[str] = None,
        mac: Optional[str] = None,
    ) -> dict:
        """Query registered agents directly from storage with optional filters.

        This avoids an MQ round-trip for discovery, preventing the Registry from
        initiating active broadcasts while relying on stored heartbeat data.

        Args:
            skills: Comma-separated skill tag string (e.g. "vm,network").
            status: Agent status filter (online | idle | busy | offline).
            mac: MAC address filter.

        Returns:
            Response payload dict containing agents list and total count.
        """
        filter_skills = [s.strip() for s in skills.split(",")] if skills else None

        # Query storage directly
        agents = await self._storage.filter_agents(
            skills=filter_skills,
            status=status,
            mac=mac,
        )

        return {
            "agents": [a.model_dump() for a in agents],
            "total": len(agents),
        }

    # -----------------------------------------------------------------------
    # Direct-storage operations
    # -----------------------------------------------------------------------

    async def get(self, agent_id: str) -> AgentRecord:
        """Retrieve a single agent record directly from storage.

        Args:
            agent_id: The unique agent identifier.

        Returns:
            The AgentRecord for the given agent_id.

        Raises:
            AgentNotFoundError: No agent with that ID exists in storage.
        """
        record = await self._storage.get_agent(agent_id)
        if not record:
            raise AgentNotFoundError(agent_id)
        return record

    async def update_permissions(
        self, agent_id: str, body: dict
    ) -> dict:
        """Update collaboration permission flags for an agent.

        Accepted keys in *body*: allow_create_discussion, allow_create_cowork.
        Unknown keys are silently ignored.

        Args:
            agent_id: The unique agent identifier.
            body: Dict with permission flag overrides.

        Returns:
            Dict with success=True and the updated permissions dict.

        Raises:
            AgentNotFoundError: No agent with that ID exists in storage.
        """
        record = await self._storage.get_agent(agent_id)
        if not record:
            raise AgentNotFoundError(agent_id)

        if "allow_create_discussion" in body:
            record.permissions.allow_create_discussion = body["allow_create_discussion"]
        if "allow_create_cowork" in body:
            record.permissions.allow_create_cowork = body["allow_create_cowork"]

        await self._storage.put_agent(agent_id, record)
        return {"success": True, "permissions": record.permissions.model_dump()}
