"""CollaborationManager for Cowork lifecycle management.

Handles creation, closure, listing, and detail queries for collaboration
sessions (both discussion-mode and task-mode). Also subscribes to the
a2a.cowork.* wildcard topic to track participant join/leave control events.

Participant tracking:
  - When an agent publishes {action: "join"} to a2a.cowork.{id}, the Registry
    records the agent_id and joined_at timestamp.
  - When an agent publishes {action: "leave"}, the participant is removed.
  - All other actions (e.g. action="message") on these topics are agent-to-agent
    traffic and are silently ignored by the registry.
  - Messages targeting an unknown cowork_id are also ignored.
"""

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import TopicsConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import (
    CoworkCreateResponse,
    CoworkGetResponse,
)
from agent_registry.models.records import CoworkRecord
from agent_registry.mq.adapter import MQAdapter

logger = logging.getLogger(__name__)


class CollaborationManager:
    """Manages Cowork collaboration sessions (discussion and task modes).

    Subscribes to configurable cowork management subjects, handles
    create/close/list/get operations, enforces agent permissions, and tracks
    participants via wildcard subscriptions on the a2a.cowork.* topic.
    """

    def __init__(
        self,
        mq: MQAdapter,
        storage: InMemoryStorage,
        topics: TopicsConfig | None = None,
    ) -> None:
        self._mq = mq
        self._storage = storage
        self._topics = topics or TopicsConfig()

    async def start(self) -> None:
        """Subscribe to all cowork management and participant-tracking subjects."""
        # Management plane — registry.cowork.*
        await self._mq.subscribe(self._topics.cowork_create, self._on_cowork_create)
        await self._mq.subscribe(self._topics.cowork_close, self._on_cowork_close)
        await self._mq.subscribe(self._topics.cowork_list, self._on_cowork_list)
        await self._mq.subscribe(self._topics.cowork_get, self._on_cowork_get)

        # Data plane — track join/leave on a2a.cowork.*
        await self._mq.subscribe("a2a.cowork.*", self._on_cowork_message)

        logger.info(
            "CollaborationManager started — subscribed to cowork management "
            "and participant-tracking subjects"
        )

    # -----------------------------------------------------------------------
    # Cowork handlers
    # -----------------------------------------------------------------------

    async def handle_cowork_create(
        self, envelope: RegistryEnvelope
    ) -> CoworkCreateResponse:
        """Create a new collaboration session (discussion or task mode).

        Checks agent permissions, generates a cowork_id, allocates a topic
        following the pattern a2a.cowork.{cowork_id}, stores the record,
        and broadcasts a cowork.created notification.
        """
        agent_id = envelope.source
        agent_record = await self._storage.get_agent(agent_id)

        if not agent_record:
            logger.warning(
                "cowork_create rejected: agent %s is not registered", agent_id
            )
            return CoworkCreateResponse(
                success=False,
                error="AGENT_NOT_REGISTERED: agent must register before creating coworks",
            )

        if agent_record.card.status == "offline":
            logger.warning(
                "cowork_create rejected: agent %s is offline", agent_id
            )
            return CoworkCreateResponse(
                success=False,
                error="AGENT_OFFLINE: agent must be online to create coworks",
            )

        if not agent_record.permissions.allow_create_cowork:
            return CoworkCreateResponse(
                success=False,
                error="PERMISSION_DENIED: agent not allowed to create coworks",
            )

        name = envelope.payload.get("name")
        description = envelope.payload.get("description")
        if not name or not description:
            return CoworkCreateResponse(
                success=False,
                error="name and description are required",
            )

        mode = envelope.payload.get("mode", "discussion")
        if mode not in ("discussion", "task"):
            mode = "discussion"

        cowork_id = f"cowork-{uuid.uuid4().hex[:8]}"
        topic = f"a2a.cowork.{cowork_id}"

        record = CoworkRecord(
            cowork_id=cowork_id,
            topic=topic,
            mode=mode,
            creator_id=agent_id,
            name=name,
            description=description,
            max_participants=envelope.payload.get("max_participants"),
            ttl=envelope.payload.get("ttl"),
            created_at=datetime.now(UTC),
        )
        await self._storage.put_cowork(cowork_id, record)

        logger.info(
            "Cowork created: id=%s mode=%s topic=%s creator=%s",
            cowork_id, mode, topic, agent_id,
        )

        # Broadcast cowork.created notification
        broadcast_envelope = RegistryEnvelope(
            source=agent_id,
            message_type="event",
            action="cowork.created",
            resource_type="cowork",
            payload={
                "cowork_id": cowork_id,
                "topic": topic,
                "content": {
                    "text": name,
                    "description": description,
                    "mode": mode,
                    "conversation": envelope.payload.get("conversation", []),
                },
            },
        )
        await self._mq.publish(
            "a2a.agent.broadcast.all",
            broadcast_envelope.model_dump_json().encode(),
        )

        return CoworkCreateResponse(success=True, cowork_id=cowork_id, topic=topic)

    async def handle_cowork_close(
        self, envelope: RegistryEnvelope
    ) -> CoworkCreateResponse:
        """Close (remove) a cowork."""
        cowork_id = envelope.payload.get("cowork_id")
        if not cowork_id:
            return CoworkCreateResponse(success=False, error="cowork_id is required")

        removed = await self._storage.remove_cowork(cowork_id)
        if not removed:
            return CoworkCreateResponse(
                success=False,
                error=f"Cowork '{cowork_id}' not found",
            )

        logger.info("Cowork closed: id=%s", cowork_id)
        return CoworkCreateResponse(success=True, cowork_id=cowork_id)

    async def handle_cowork_list(
        self, envelope: RegistryEnvelope
    ) -> dict[str, Any]:
        """List all active coworks with full detail including participants."""
        coworks = await self._storage.list_coworks()
        return {
            "coworks": [c.model_dump() for c in coworks],
            "total": len(coworks),
        }

    async def handle_cowork_get(
        self, envelope: RegistryEnvelope
    ) -> CoworkGetResponse:
        """Get a single cowork record by cowork_id."""
        cowork_id = envelope.payload.get("cowork_id")
        if not cowork_id:
            return CoworkGetResponse(success=False, error="cowork_id is required")

        record = await self._storage.get_cowork(cowork_id)
        if not record:
            return CoworkGetResponse(
                success=False,
                error=f"Cowork '{cowork_id}' not found",
            )

        return CoworkGetResponse(success=True, cowork=record.model_dump())

    # -----------------------------------------------------------------------
    # Participant tracking — data plane wildcard subscription
    # -----------------------------------------------------------------------

    async def _on_cowork_message(self, msg: Any) -> None:
        """Track join/leave control events on a2a.cowork.{cowork_id}.

        Only handles participant control actions (join/leave).  All other
        actions (e.g. "message") are agent-to-agent traffic that the registry
        must not process.
        """
        subject: str = getattr(msg, "subject", "") or ""
        parts = subject.split(".")
        if len(parts) < 3:
            return
        cowork_id = parts[2]

        try:
            body = json.loads(msg.data)
        except Exception:
            return

        action = body.get("action")

        # Registry only handles participant control actions; agent-to-agent
        # messages (action="message" etc.) are not registry business.
        if action not in ("join", "leave"):
            logger.debug(
                "Cowork message ignored (not a control action): "
                "cowork=%s action=%s",
                cowork_id, action,
            )
            return

        # Validate the cowork exists before acting on it.
        cowork_record = await self._storage.get_cowork(cowork_id)
        if not cowork_record:
            logger.warning(
                "Cowork control action ignored: unknown cowork_id=%s action=%s",
                cowork_id, action,
            )
            return

        agent_id = body.get("agent_id") or body.get("source")
        if not agent_id:
            return

        if action == "join":
            agent_record = await self._storage.get_agent(agent_id)
            if not agent_record or agent_record.card.status == "offline":
                logger.warning(
                    "Cowork join ignored: agent %s is not registered or offline "
                    "(cowork=%s)",
                    agent_id, cowork_id,
                )
                return
            added = await self._storage.add_cowork_participant(cowork_id, agent_id)
            if added:
                logger.info(
                    "Cowork participant joined: cowork=%s agent=%s",
                    cowork_id, agent_id,
                )
        elif action == "leave":
            record = await self._storage.get_cowork(cowork_id)
            if record:
                async with self._storage._lock:  # noqa: SLF001
                    record.participants = [
                        p for p in record.participants if p.agent_id != agent_id
                    ]
                logger.info(
                    "Cowork participant left: cowork=%s agent=%s",
                    cowork_id, agent_id,
                )

    # -----------------------------------------------------------------------
    # MQ message handlers (internal callbacks — management plane)
    # -----------------------------------------------------------------------

    async def _on_cowork_create(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cowork_create(envelope)
        await self._reply(msg, envelope, "cowork_create", response.model_dump())

    async def _on_cowork_close(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cowork_close(envelope)
        await self._reply(msg, envelope, "cowork_close", response.model_dump())

    async def _on_cowork_list(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cowork_list(envelope)
        await self._reply(msg, envelope, "cowork_list", response)

    async def _on_cowork_get(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cowork_get(envelope)
        await self._reply(msg, envelope, "cowork_get", response.model_dump())

    # -----------------------------------------------------------------------
    # Reply helper
    # -----------------------------------------------------------------------

    @staticmethod
    def _get_reply_subject(msg: Any, envelope: RegistryEnvelope) -> str | None:
        """Determine the reply subject for a message.

        Prefers envelope.reply_to (application-level) over msg.reply,
        which in JetStream durable consumers is the ACK address.
        """
        if envelope.reply_to:
            return envelope.reply_to
        reply = getattr(msg, "reply", None)
        if reply and not reply.startswith("$JS.ACK."):
            return reply
        return None

    async def _reply(
        self,
        msg: Any,
        envelope: RegistryEnvelope,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        """Send a reply envelope if a reply subject is available."""
        reply_to = self._get_reply_subject(msg, envelope)
        if reply_to:
            response_envelope = RegistryEnvelope(
                source="registry",
                request_id=envelope.request_id,
                message_type="res",
                action=action,
                resource_type="cowork",
                payload=payload,
            )
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
