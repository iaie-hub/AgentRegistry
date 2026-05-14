"""CollaborationManager for Discussion and Cotask lifecycle management.

Handles creation, closure, and listing of discussion sessions and
collaborative tasks. Subscribes to configurable discussion and cotask
subjects on startup.
"""

import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import TopicsConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import CotaskCreateResponse, DiscussionCreateResponse
from agent_registry.models.records import CotaskRecord, DiscussionRecord
from agent_registry.mq.adapter import MQAdapter

logger = logging.getLogger(__name__)


class CollaborationManager:
    """Manages Discussion and Cotask collaboration sessions.

    Subscribes to configurable discussion and cotask subjects,
    handles create/close/list operations, and enforces agent permissions.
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
        """Subscribe to discussion and cotask subjects."""
        await self._mq.subscribe(
            self._topics.discussion_create, self._on_discussion_create
        )
        await self._mq.subscribe(
            self._topics.discussion_close, self._on_discussion_close
        )
        await self._mq.subscribe(
            self._topics.discussion_list, self._on_discussion_list
        )
        await self._mq.subscribe(
            self._topics.cotask_create, self._on_cotask_create
        )
        await self._mq.subscribe(
            self._topics.cotask_close, self._on_cotask_close
        )
        await self._mq.subscribe(
            self._topics.cotask_list, self._on_cotask_list
        )
        logger.info("CollaborationManager started — subscribed to discussion and cotask subjects")

    # -----------------------------------------------------------------------
    # Discussion handlers
    # -----------------------------------------------------------------------

    async def handle_discussion_create(
        self, envelope: RegistryEnvelope
    ) -> DiscussionCreateResponse:
        """Create a new discussion session.

        Checks agent permissions, generates a discussion_id, allocates a topic
        following the pattern a2a.discussion.{discussion_id}, stores the record,
        and returns the response.
        """
        agent_id = envelope.source
        agent_record = await self._storage.get_agent(agent_id)

        # Check permissions — deny if agent exists and permission is disabled
        if agent_record and not agent_record.permissions.allow_create_discussion:
            return DiscussionCreateResponse(
                success=False,
                error="PERMISSION_DENIED: agent not allowed to create discussions",
            )

        # Validate payload
        topic_name = envelope.payload.get("topic_name")
        description = envelope.payload.get("description")
        if not topic_name or not description:
            return DiscussionCreateResponse(
                success=False,
                error="topic_name and description are required",
            )

        # Generate discussion_id and topic
        discussion_id = f"disc-{uuid.uuid4().hex[:8]}"
        topic = f"a2a.discussion.{discussion_id}"

        # Store record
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
            discussion_id,
            topic,
            agent_id,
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
            return DiscussionCreateResponse(
                success=False, error="discussion_id is required"
            )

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
        """List all active discussions."""
        discussions = await self._storage.list_discussions()
        return {
            "discussions": [d.model_dump() for d in discussions],
            "total": len(discussions),
        }

    # -----------------------------------------------------------------------
    # Cotask handlers
    # -----------------------------------------------------------------------

    async def handle_cotask_create(
        self, envelope: RegistryEnvelope
    ) -> CotaskCreateResponse:
        """Create a new collaborative task.

        Checks agent permissions, generates a task_id, allocates a topic
        following the pattern a2a.cotask.{task_id}, stores the record,
        and returns the response.
        """
        agent_id = envelope.source
        agent_record = await self._storage.get_agent(agent_id)

        # Check permissions — deny if agent exists and permission is disabled
        if agent_record and not agent_record.permissions.allow_create_cotask:
            return CotaskCreateResponse(
                success=False,
                error="PERMISSION_DENIED: agent not allowed to create cotasks",
            )

        # Validate payload
        task_name = envelope.payload.get("task_name")
        description = envelope.payload.get("description")
        if not task_name or not description:
            return CotaskCreateResponse(
                success=False,
                error="task_name and description are required",
            )

        # Generate task_id and topic
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        topic = f"a2a.cotask.{task_id}"

        # Store record
        record = CotaskRecord(
            task_id=task_id,
            topic=topic,
            creator_id=agent_id,
            task_name=task_name,
            description=description,
            required_skills=envelope.payload.get("required_skills", []),
            created_at=datetime.now(UTC),
        )
        await self._storage.put_cotask(task_id, record)

        logger.info(
            "Cotask created: id=%s topic=%s creator=%s",
            task_id,
            topic,
            agent_id,
        )

        return CotaskCreateResponse(
            success=True,
            task_id=task_id,
            topic=topic,
        )

    async def handle_cotask_close(
        self, envelope: RegistryEnvelope
    ) -> CotaskCreateResponse:
        """Close (remove) a cotask."""
        task_id = envelope.payload.get("task_id")
        if not task_id:
            return CotaskCreateResponse(
                success=False, error="task_id is required"
            )

        removed = await self._storage.remove_cotask(task_id)
        if not removed:
            return CotaskCreateResponse(
                success=False,
                error=f"Cotask '{task_id}' not found",
            )

        logger.info("Cotask closed: id=%s", task_id)
        return CotaskCreateResponse(success=True, task_id=task_id)

    async def handle_cotask_list(
        self, envelope: RegistryEnvelope
    ) -> dict[str, Any]:
        """List all active cotasks."""
        cotasks = await self._storage.list_cotasks()
        return {
            "cotasks": [c.model_dump() for c in cotasks],
            "total": len(cotasks),
        }

    # -----------------------------------------------------------------------
    # MQ message handlers (internal callbacks)
    # -----------------------------------------------------------------------

    async def _on_discussion_create(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_create(envelope)
        await self._reply(msg, envelope, "discussion_create_response", response.model_dump())

    async def _on_discussion_close(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_close(envelope)
        await self._reply(msg, envelope, "discussion_close_response", response.model_dump())

    async def _on_discussion_list(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_discussion_list(envelope)
        await self._reply(msg, envelope, "discussion_list_response", response)

    async def _on_cotask_create(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cotask_create(envelope)
        await self._reply(msg, envelope, "cotask_create_response", response.model_dump())

    async def _on_cotask_close(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cotask_close(envelope)
        await self._reply(msg, envelope, "cotask_close_response", response.model_dump())

    async def _on_cotask_list(self, msg: Any) -> None:
        envelope = RegistryEnvelope.model_validate_json(msg.data)
        response = await self.handle_cotask_list(envelope)
        await self._reply(msg, envelope, "cotask_list_response", response)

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

    async def _reply(self, msg: Any, envelope: RegistryEnvelope,
                     action: str, payload: dict[str, Any]) -> None:
        """Send a reply envelope if a reply subject is available."""
        reply_to = self._get_reply_subject(msg, envelope)
        if reply_to:
            response_envelope = RegistryEnvelope(
                source="registry",
                action=action,
                resource_type="collaboration",
                payload=payload,
            )
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
