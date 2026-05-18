"""CollaborationManager for Discussion and Cowork lifecycle management.

Handles creation, closure, listing, and detail queries for discussion sessions
and collaborative tasks. Also subscribes to the a2a.discussion.* and
a2a.cowork.* wildcard topics to track participant join/leave control events.

Participant tracking:
  - When an agent publishes {action: "join"} to a2a.discussion.{id} or
    a2a.cowork.{id}, the Registry records the agent_id and joined_at timestamp.
  - When an agent publishes {action: "leave"}, the participant is removed.
  - All other actions (e.g. action="message") on these topics are agent-to-agent
    traffic and are silently ignored by the registry.
  - Messages targeting an unknown discussion_id or task_id are also ignored.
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
    DiscussionCreateResponse,
    DiscussionGetResponse,
)
from agent_registry.models.records import CoworkRecord, DiscussionRecord
from agent_registry.mq.adapter import MQAdapter

logger = logging.getLogger(__name__)


class CollaborationManager:
    """Manages Discussion and Cowork collaboration sessions.

    Subscribes to configurable discussion and cowork management subjects,
    handles create/close/list/get operations, enforces agent permissions,
    and tracks participants via wildcard subscriptions on the a2a topics.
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
        """Subscribe to all discussion, cowork, and participant-tracking subjects."""
        # Management plane — registry.discussion.*
        await self._mq.subscribe(self._topics.discussion_create, self._on_discussion_create)
        await self._mq.subscribe(self._topics.discussion_close, self._on_discussion_close)
        await self._mq.subscribe(self._topics.discussion_list, self._on_discussion_list)
        await self._mq.subscribe(self._topics.discussion_get, self._on_discussion_get)

        # Management plane — registry.cowork.*
        await self._mq.subscribe(self._topics.cowork_create, self._on_cowork_create)
        await self._mq.subscribe(self._topics.cowork_close, self._on_cowork_close)
        await self._mq.subscribe(self._topics.cowork_list, self._on_cowork_list)
        await self._mq.subscribe(self._topics.cowork_get, self._on_cowork_get)

        # Data plane — track join/leave on a2a.discussion.* and a2a.cowork.*
        await self._mq.subscribe("a2a.discussion.*", self._on_discussion_message)
        await self._mq.subscribe("a2a.cowork.*", self._on_cowork_message)

        logger.info(
            "CollaborationManager started — subscribed to discussion, cowork, "
            "and participant-tracking subjects"
        )

    # -----------------------------------------------------------------------
    # Discussion handlers
    # -----------------------------------------------------------------------

    async def handle_discussion_create(
        self, envelope: RegistryEnvelope
    ) -> DiscussionCreateResponse:
        """Create a new discussion session.

        Checks agent permissions, generates a discussion_id, allocates a topic
        following the pattern a2a.discussion.{discussion_id}, stores the record,
        and broadcasts a discussion.created notification.
        """
        agent_id = envelope.source
        agent_record = await self._storage.get_agent(agent_id)

        if not agent_record:
            logger.warning(
                "discussion_create rejected: agent %s is not registered", agent_id
            )
            return DiscussionCreateResponse(
                success=False,
                error="AGENT_NOT_REGISTERED: agent must register before creating discussions",
            )

        if agent_record.card.status == "offline":
            logger.warning(
                "discussion_create rejected: agent %s is offline", agent_id
            )
            return DiscussionCreateResponse(
                success=False,
                error="AGENT_OFFLINE: agent must be online to create discussions",
            )

        if not agent_record.permissions.allow_create_discussion:
            return DiscussionCreateResponse(
                success=False,
                error="PERMISSION_DENIED: agent not allowed to create discussions",
            )

        topic_name = envelope.payload.get("topic_name")
        description = envelope.payload.get("description")
        if not topic_name or not description:
            return DiscussionCreateResponse(
                success=False,
                error="topic_name and description are required",
            )

        discussion_id = f"disc-{uuid.uuid4().hex[:8]}"
        topic = f"a2a.discussion.{discussion_id}"

        record = DiscussionRecord(
            discussion_id=discussion_id,
            topic=topic,
            creator_id=agent_id,
            topic_name=topic_name,
            description=description,
            tags=envelope.payload.get("tags", []),
            created_at=datetime.now(UTC),
        )
        await self._storage.put_discussion(discussion_id, record)

        logger.info(
            "Discussion created: id=%s topic=%s creator=%s",
            discussion_id, topic, agent_id,
        )

        # Broadcast discussion.created notification per doc/agent/collaboration.md §1.5
        broadcast_envelope = RegistryEnvelope(
            source=agent_id,
            message_type="event",
            action="discussion.created",
            resource_type="discussion",
            payload={
                "discussion_id": discussion_id,
                "topic": topic,
                "content": {
                    "text": topic_name,
                    "description": description,
                    "tags": envelope.payload.get("tags", []),
                    "conversation": envelope.payload.get("conversation", []),
                },
            },
        )
        await self._mq.publish(
            "a2a.agent.broadcast.all",
            broadcast_envelope.model_dump_json().encode(),
        )

        return DiscussionCreateResponse(
            success=True,
            discussion_id=discussion_id,
            topic=topic,
        )

    async def handle_discussion_close(
        self, envelope: RegistryEnvelope
    ) -> DiscussionCreateResponse:
        """Close (remove) a discussion."""
        discussion_id = envelope.payload.get("discussion_id")
        if not discussion_id:
            return DiscussionCreateResponse(success=False, error="discussion_id is required")

        removed = await self._storage.remove_discussion(discussion_id)
        if not removed:
            return DiscussionCreateResponse(
                success=False,
                error=f"Discussion '{discussion_id}' not found",
            )

        logger.info("Discussion closed: id=%s", discussion_id)
        return DiscussionCreateResponse(success=True, discussion_id=discussion_id)

    async def handle_discussion_list(
        self, envelope: RegistryEnvelope
    ) -> dict[str, Any]:
        """List all active discussions with full detail including participants."""
        discussions = await self._storage.list_discussions()
        return {
            "discussions": [d.model_dump() for d in discussions],
            "total": len(discussions),
        }

    async def handle_discussion_get(
        self, envelope: RegistryEnvelope
    ) -> DiscussionGetResponse:
        """Get a single discussion record by discussion_id."""
        discussion_id = envelope.payload.get("discussion_id")
        if not discussion_id:
            return DiscussionGetResponse(success=False, error="discussion_id is required")

        record = await self._storage.get_discussion(discussion_id)
        if not record:
            return DiscussionGetResponse(
                success=False,
                error=f"Discussion '{discussion_id}' not found",
            )

        return DiscussionGetResponse(success=True, discussion=record.model_dump())

    # -----------------------------------------------------------------------
    # Cowork handlers
    # -----------------------------------------------------------------------

    async def handle_cowork_create(
        self, envelope: RegistryEnvelope
    ) -> CoworkCreateResponse:
        """Create a new collaborative task.

        Checks agent permissions, generates a task_id, allocates a topic
        following the pattern a2a.cowork.{task_id}, stores the record,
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

        task_name = envelope.payload.get("task_name")
        description = envelope.payload.get("description")
        if not task_name or not description:
            return CoworkCreateResponse(
                success=False,
                error="task_name and description are required",
            )

        task_id = f"task-{uuid.uuid4().hex[:8]}"
        topic = f"a2a.cowork.{task_id}"

        record = CoworkRecord(
            task_id=task_id,
            topic=topic,
            creator_id=agent_id,
            task_name=task_name,
            description=description,
            required_skills=envelope.payload.get("required_skills", []),
            created_at=datetime.now(UTC),
        )
        await self._storage.put_cowork(task_id, record)

        logger.info(
            "Cowork created: id=%s topic=%s creator=%s",
            task_id, topic, agent_id,
        )

        # Broadcast cowork.created notification per doc/agent/collaboration.md §2.5
        broadcast_envelope = RegistryEnvelope(
            source=agent_id,
            message_type="event",
            action="cowork.created",
            resource_type="cowork",
            payload={
                "task_id": task_id,
                "topic": topic,
                "content": {
                    "text": task_name,
                    "description": description,
                    "required_skills": envelope.payload.get("required_skills", []),
                    "conversation": envelope.payload.get("conversation", []),
                },
            },
        )
        await self._mq.publish(
            "a2a.agent.broadcast.all",
            broadcast_envelope.model_dump_json().encode(),
        )

        return CoworkCreateResponse(success=True, task_id=task_id, topic=topic)

    async def handle_cowork_close(
        self, envelope: RegistryEnvelope
    ) -> CoworkCreateResponse:
        """Close (remove) a cowork."""
        task_id = envelope.payload.get("task_id")
        if not task_id:
            return CoworkCreateResponse(success=False, error="task_id is required")

        removed = await self._storage.remove_cowork(task_id)
        if not removed:
            return CoworkCreateResponse(
                success=False,
                error=f"Cowork '{task_id}' not found",
            )

        logger.info("Cowork closed: id=%s", task_id)
        return CoworkCreateResponse(success=True, task_id=task_id)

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
        """Get a single cowork record by task_id."""
        task_id = envelope.payload.get("task_id")
        if not task_id:
            return CoworkGetResponse(success=False, error="task_id is required")

        record = await self._storage.get_cowork(task_id)
        if not record:
            return CoworkGetResponse(
                success=False,
                error=f"Cowork '{task_id}' not found",
            )

        return CoworkGetResponse(success=True, cowork=record.model_dump())

    # -----------------------------------------------------------------------
    # Participant tracking — data plane wildcard subscriptions
    # -----------------------------------------------------------------------

    async def _on_discussion_message(self, msg: Any) -> None:
        """Track join/leave control events on a2a.discussion.{discussion_id}.

        Only handles participant control actions (join/leave).  All other
        actions (e.g. "message") are agent-to-agent traffic that the registry
        must not process.
        """
        subject: str = getattr(msg, "subject", "") or ""
        # Extract discussion_id from subject: a2a.discussion.<id>
        parts = subject.split(".")
        if len(parts) < 3:
            return
        discussion_id = parts[2]

        try:
            body = json.loads(msg.data)
        except Exception:
            return

        action = body.get("action")

        # Registry only handles participant control actions; agent-to-agent
        # messages (action="message" etc.) are not registry business.
        if action not in ("join", "leave"):
            logger.debug(
                "Discussion message ignored (not a control action): "
                "discussion=%s action=%s",
                discussion_id, action,
            )
            return

        # Validate the discussion exists before acting on it.
        discussion_record = await self._storage.get_discussion(discussion_id)
        if not discussion_record:
            logger.warning(
                "Discussion control action ignored: unknown discussion_id=%s action=%s",
                discussion_id, action,
            )
            return

        agent_id = body.get("agent_id") or body.get("source")
        if not agent_id:
            return

        if action == "join":
            agent_record = await self._storage.get_agent(agent_id)
            if not agent_record or agent_record.card.status == "offline":
                logger.warning(
                    "Discussion join ignored: agent %s is not registered or offline "
                    "(discussion=%s)",
                    agent_id, discussion_id,
                )
                return
            added = await self._storage.add_discussion_participant(discussion_id, agent_id)
            if added:
                logger.info(
                    "Discussion participant joined: discussion=%s agent=%s",
                    discussion_id, agent_id,
                )
        elif action == "leave":
            record = await self._storage.get_discussion(discussion_id)
            if record:
                async with self._storage._lock:  # noqa: SLF001
                    record.participants = [
                        p for p in record.participants if p.agent_id != agent_id
                    ]
                logger.info(
                    "Discussion participant left: discussion=%s agent=%s",
                    discussion_id, agent_id,
                )

    async def _on_cowork_message(self, msg: Any) -> None:
        """Track join/leave control events on a2a.cowork.{task_id}.

        Only handles participant control actions (join/leave).  All other
        actions (e.g. "message") are agent-to-agent traffic that the registry
        must not process.
        """
        subject: str = getattr(msg, "subject", "") or ""
        parts = subject.split(".")
        if len(parts) < 3:
            return
        task_id = parts[2]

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
                "task=%s action=%s",
                task_id, action,
            )
            return

        # Validate the cowork exists before acting on it.
        cowork_record = await self._storage.get_cowork(task_id)
        if not cowork_record:
            logger.warning(
                "Cowork control action ignored: unknown task_id=%s action=%s",
                task_id, action,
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
                    "(task=%s)",
                    agent_id, task_id,
                )
                return
            added = await self._storage.add_cowork_participant(task_id, agent_id)
            if added:
                logger.info(
                    "Cowork participant joined: task=%s agent=%s",
                    task_id, agent_id,
                )
        elif action == "leave":
            record = await self._storage.get_cowork(task_id)
            if record:
                async with self._storage._lock:  # noqa: SLF001
                    record.participants = [
                        p for p in record.participants if p.agent_id != agent_id
                    ]
                logger.info(
                    "Cowork participant left: task=%s agent=%s",
                    task_id, agent_id,
                )

    # -----------------------------------------------------------------------
    # MQ message handlers (internal callbacks — management plane)
    # -----------------------------------------------------------------------

    async def _on_discussion_create(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_create(envelope)
        await self._reply(msg, envelope, "discussion_create", response.model_dump())

    async def _on_discussion_close(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_close(envelope)
        await self._reply(msg, envelope, "discussion_close", response.model_dump())

    async def _on_discussion_list(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_list(envelope)
        await self._reply(msg, envelope, "discussion_list", response)

    async def _on_discussion_get(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_get(envelope)
        await self._reply(msg, envelope, "discussion_get", response.model_dump())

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
                resource_type="collaboration",
                payload=payload,
            )
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
