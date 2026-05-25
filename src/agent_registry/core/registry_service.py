"""Registry service orchestrating agent registration, deregistration, and discovery.

Handles incoming MQ messages on configurable subjects (default: registry.agent.register,
registry.agent.deregister, registry.agent.discover). Coordinates with InMemoryStorage,
TopicAllocator, and MQAdapter to manage agent lifecycle.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from agent_registry.core.storage import InMemoryStorage
from agent_registry.core.topic_allocator import TopicAllocator
from agent_registry.models.agent import AgentCard
from agent_registry.models.config import TopicsConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import (
    AgentDeregisterResponse,
    AgentDiscoverResponse,
    AgentEventPayload,
    AgentRegisterResponse,
)
from agent_registry.models.records import AgentRecord, GroupingCriteria, GroupRecord
from agent_registry.mq.adapter import MQAdapter

if TYPE_CHECKING:
    from agent_registry.egress.webhook import WebhookEgress

logger = logging.getLogger(__name__)


class RegistryService:
    """Orchestrates agent registration, deregistration, and discovery.

    Subscribes to configurable registry subjects on startup. Processes
    incoming envelopes and replies with appropriate responses.
    """

    def __init__(
        self,
        mq: MQAdapter,
        storage: InMemoryStorage,
        topic_allocator: TopicAllocator,
        egress: WebhookEgress | None = None,
        topics: TopicsConfig | None = None,
        message_max_age: int = 30000,
    ) -> None:
        self._mq = mq
        self._storage = storage
        self._topic_allocator = topic_allocator
        self._egress = egress
        self._topics = topics or TopicsConfig()
        self._default_ttl = 180000  # ms (180 seconds)
        self._message_max_age = message_max_age  # ms — messages older than this are discarded

    async def start(self) -> None:
        """Subscribe to registry subjects."""
        await self._mq.subscribe(self._topics.agent_register, self._on_register)
        await self._mq.subscribe(self._topics.agent_deregister, self._on_deregister)
        await self._mq.subscribe(self._topics.agent_discover, self._on_discover)
        logger.info("RegistryService started, subscribed to registry.agent.* subjects")

    # -----------------------------------------------------------------------
    # Message Handlers (NATS callbacks)
    # -----------------------------------------------------------------------

    @staticmethod
    def _get_reply_subject(msg, envelope: RegistryEnvelope) -> str | None:
        """Determine the reply subject for a message.

        Prefers envelope.reply_to (application-level) over msg.reply,
        which in JetStream durable consumers is the ACK address rather
        than the client's inbox.
        """
        if envelope.reply_to:
            return envelope.reply_to
        reply = getattr(msg, "reply", None)
        if reply and not reply.startswith("$JS.ACK."):
            return reply
        return None

    def _is_message_expired(self, envelope: RegistryEnvelope) -> bool:
        """Check if a message is too old to process.

        Compares envelope.timestamp against current time. Messages older
        than message_max_age are considered expired (stale from JetStream
        backlog after Registry restart).
        """
        now_ms = int(datetime.now(UTC).timestamp() * 1000)
        age_ms = now_ms - envelope.timestamp
        if age_ms > self._message_max_age:
            logger.info(
                "Discarding expired message: action='%s' source='%s' age=%dms (max=%dms)",
                envelope.action,
                envelope.source,
                age_ms,
                self._message_max_age,
            )
            return True
        return False

    async def _on_register(self, msg) -> None:
        """Handle incoming registration messages from NATS."""
        envelope: RegistryEnvelope | None = None
        try:
            envelope = RegistryEnvelope.model_validate_json(msg.data)

            # Discard expired messages from JetStream backlog
            if self._is_message_expired(envelope):
                return

            agent_id = envelope.payload.get("agent_id", "<unknown>")
            logger.info("Processing register request: agent_id='%s' source='%s'", agent_id, envelope.source)
            response = await self.handle_register(envelope)
        except Exception as e:
            logger.warning("Failed to process registration message: %s", e)
            response = AgentRegisterResponse(
                success=False, error=f"Failed to process message: {e}"
            )

        response_envelope = RegistryEnvelope(
            source="registry",
            request_id=envelope.request_id if envelope else None,
            message_type="res",
            action="register",
            resource_type="agent",
            payload=response.model_dump(),
        )
        reply_to = self._get_reply_subject(msg, envelope) if envelope else None
        if reply_to:
            logger.debug("Sending register response to reply_to='%s' success=%s", reply_to, response.success)
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
        else:
            logger.debug("No reply_to for register request, response not sent")

    async def _on_deregister(self, msg) -> None:
        """Handle incoming deregistration messages from NATS."""
        envelope: RegistryEnvelope | None = None
        try:
            envelope = RegistryEnvelope.model_validate_json(msg.data)

            # Discard expired messages from JetStream backlog
            if self._is_message_expired(envelope):
                return

            agent_id = envelope.payload.get("agent_id", "<unknown>")
            logger.info("Processing deregister request: agent_id='%s' source='%s'", agent_id, envelope.source)
            response = await self.handle_deregister(envelope)
        except Exception as e:
            logger.warning("Failed to process deregistration message: %s", e)
            response = AgentDeregisterResponse(
                success=False, error=f"Failed to process message: {e}"
            )

        response_envelope = RegistryEnvelope(
            source="registry",
            request_id=envelope.request_id if envelope else None,
            message_type="res",
            action="deregister",
            resource_type="agent",
            payload=response.model_dump(),
        )
        reply_to = self._get_reply_subject(msg, envelope) if envelope else None
        if reply_to:
            logger.debug("Sending deregister response to reply_to='%s' success=%s", reply_to, response.success)
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
        else:
            logger.debug("No reply_to for deregister request, response not sent")

    async def _on_discover(self, msg) -> None:
        """Handle incoming discovery messages from NATS."""
        import time
        perf_start = time.monotonic()
        envelope: RegistryEnvelope | None = None
        try:
            envelope = RegistryEnvelope.model_validate_json(msg.data)
            filter_skills = envelope.payload.get("filter_skills")
            filter_status = envelope.payload.get("filter_status")
            filter_mac = envelope.payload.get("filter_mac")
            logger.info(
                "Processing discover request: source='%s' filter_skills=%s filter_status=%s filter_mac=%s",
                envelope.source, filter_skills, filter_status, filter_mac,
            )
            response = await self.handle_discover(envelope)
        except Exception as e:
            logger.warning("Failed to process discovery message: %s", e)
            response = AgentDiscoverResponse(agents=[], total=0)

        response_envelope = RegistryEnvelope(
            source="registry",
            request_id=envelope.request_id if envelope else None,
            message_type="res",
            action="discover",
            resource_type="agent",
            payload=response.model_dump(),
        )
        reply_to = self._get_reply_subject(msg, envelope) if envelope else None
        if reply_to:
            perf_before_publish = time.monotonic()
            logger.debug("Sending discover response to reply_to='%s' total=%d", reply_to, response.total)
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
            perf_end = time.monotonic()
            total_ms = (perf_end - perf_start) * 1000
            if total_ms > 100:
                logger.warning(
                    "[perf:discover] slow discover: total=%.1fms query=%.1fms serialize+publish=%.1fms total_agents=%d source=%s",
                    total_ms,
                    (perf_before_publish - perf_start) * 1000,
                    (perf_end - perf_before_publish) * 1000,
                    response.total,
                    envelope.source if envelope else "unknown",
                )
            else:
                logger.info(
                    "[perf:discover] discover complete: total=%.1fms total_agents=%d source=%s",
                    total_ms, response.total, envelope.source if envelope else "unknown",
                )
        else:
            logger.debug("No reply_to for discover request, response not sent")

    # -----------------------------------------------------------------------
    # Core Logic
    # -----------------------------------------------------------------------

    async def handle_register(
        self, envelope: RegistryEnvelope
    ) -> AgentRegisterResponse:
        """Process agent registration.

        Validates the AgentCard, checks for agent_id conflicts, stores the
        record, and broadcasts an online event for new registrations.

        If the requested agent_id is already occupied by an agent with a different MAC address,
        returns a failure with error code "AGENT_ID_CONFLICT".
        If it matches the MAC address of an existing agent, performs an idempotent re-registration.
        """
        # Validate AgentCard from payload
        try:
            card = AgentCard(**envelope.payload)
        except Exception as e:
            logger.warning("Invalid AgentCard in register payload: %s", e)
            return AgentRegisterResponse(
                success=False, error=f"Invalid AgentCard: {e}"
            )

        # ------------------------------------------------------------------
        # Conflict detection: reject if agent_id is occupied by another MAC.
        # ------------------------------------------------------------------
        existing = await self._storage.get_agent(card.agent_id)
        if existing:
            if existing.card.mac == card.mac:
                # Same agent (same MAC), allow re-registration
                all_tags: list[str] = []
                for skill in card.skills:
                    all_tags.extend(skill.tags)
                group_id = self._topic_allocator.compute_group_id(all_tags, card.mac)
                logger.debug(
                    "Agent '%s' matching MAC '%s' re-registering",
                    card.agent_id,
                    card.mac,
                )
                return await self._handle_reregistration(existing, card, all_tags, group_id)
            else:
                logger.info(
                    "agent_id '%s' already occupied by MAC '%s' (new registration MAC='%s') — rejecting registration (source='%s')",
                    card.agent_id,
                    existing.card.mac,
                    card.mac,
                    envelope.source,
                )
                return AgentRegisterResponse(
                    success=False,
                    error="AGENT_ID_CONFLICT",
                )

        # Extract all skill tags for grouping
        all_tags: list[str] = []
        for skill in card.skills:
            all_tags.extend(skill.tags)

        # Compute group ID from skill tags + MAC
        group_id = self._topic_allocator.compute_group_id(all_tags, card.mac)
        logger.debug(
            "Computed group_id='%s' for agent='%s' tags=%s mac='%s'",
            group_id, card.agent_id, all_tags, card.mac,
        )

        logger.debug("New agent '%s', handling first-time registration", card.agent_id)
        return await self._handle_new_registration(card, all_tags, group_id)

    async def _handle_reregistration(
        self,
        existing: AgentRecord,
        card: AgentCard,
        all_tags: list[str],
        group_id: str,
    ) -> AgentRegisterResponse:
        """Handle idempotent re-registration: update record, recompute group if skills changed."""
        # Compute old group from existing card
        old_tags: list[str] = []
        for skill in existing.card.skills:
            old_tags.extend(skill.tags)
        old_group_id = self._topic_allocator.compute_group_id(
            old_tags, existing.card.mac
        )

        group_changed = old_group_id != group_id

        # Allocate topics with new group
        topics = self._topic_allocator.allocate_topics(card.agent_id, group_id)

        # Update the existing record
        existing.card = card
        existing.topics = topics
        existing.last_seen = datetime.now(UTC)

        # If group changed, update membership
        if group_changed:
            logger.info(
                "Agent '%s' group changed during re-registration: old='%s' new='%s'",
                card.agent_id, old_group_id, group_id,
            )
            await self._storage.remove_member_from_group(
                old_group_id, card.agent_id
            )
            # Ensure new group exists
            new_group = await self._storage.get_group(group_id)
            if not new_group:
                logger.debug("Creating new group '%s' for agent '%s'", group_id, card.agent_id)
                new_group = GroupRecord(
                    group_id=group_id,
                    topic=f"a2a.agent.group.{group_id}",
                    criteria=GroupingCriteria(
                        skill_tags=sorted(set(all_tags)), mac=card.mac
                    ),
                    members=[],
                )
                await self._storage.put_group(group_id, new_group)
            await self._storage.add_member_to_group(group_id, card.agent_id)
            existing.group_ids = [group_id]

        await self._storage.put_agent(card.agent_id, existing)

        logger.info(
            "Agent '%s' re-registered (group_changed=%s) unicast='%s'",
            card.agent_id,
            group_changed,
            topics.unicast,
        )

        # Re-register with WebhookEgress if agent uses HTTP transport
        if card.transport == "http" and card.endpoint and self._egress:
            logger.debug("Re-registering HTTP agent '%s' with WebhookEgress endpoint='%s'", card.agent_id, card.endpoint)
            await self._egress.unregister_agent(card.agent_id)
            await self._egress.register_agent(
                card.agent_id, card.endpoint, topics.unicast
            )

        return AgentRegisterResponse(
            success=True,
            registration_id=existing.registration_id,
            agent_id=card.agent_id,
            topics=topics,
            ttl=self._default_ttl,
        )

    async def _handle_new_registration(
        self,
        card: AgentCard,
        all_tags: list[str],
        group_id: str,
    ) -> AgentRegisterResponse:
        """Handle new agent registration: create record, assign topics, broadcast online event."""
        # Generate unique registration ID
        registration_id = f"reg-{card.agent_id}-{uuid.uuid4().hex[:8]}"

        # Allocate topics
        topics = self._topic_allocator.allocate_topics(card.agent_id, group_id)

        # Create agent record
        now = datetime.now(UTC)
        record = AgentRecord(
            registration_id=registration_id,
            card=card,
            topics=topics,
            group_ids=[group_id],
            last_seen=now,
            registered_at=now,
            ttl=self._default_ttl,
        )

        # Store agent record
        await self._storage.put_agent(card.agent_id, record)

        # Ensure group exists and add member
        group = await self._storage.get_group(group_id)
        if not group:
            group = GroupRecord(
                group_id=group_id,
                topic=f"a2a.agent.group.{group_id}",
                criteria=GroupingCriteria(
                    skill_tags=sorted(set(all_tags)), mac=card.mac
                ),
                members=[],
            )
            await self._storage.put_group(group_id, group)
        await self._storage.add_member_to_group(group_id, card.agent_id)

        # Broadcast online event
        event = AgentEventPayload(
            agent_id=card.agent_id,
            event="online",
            topics=topics,
        )
        event_envelope = RegistryEnvelope(
            source="registry",
            message_type="event",
            action="event",
            resource_type="agent",
            payload=event.model_dump(),
        )
        await self._mq.publish(
            self._topics.agent_event_online,
            event_envelope.model_dump_json().encode(),
        )

        logger.info(
            "Agent '%s' registered with registration_id='%s', group='%s'",
            card.agent_id,
            registration_id,
            group_id,
        )

        # Register with WebhookEgress if agent uses HTTP transport
        if card.transport == "http" and card.endpoint and self._egress:
            await self._egress.register_agent(
                card.agent_id, card.endpoint, topics.unicast
            )

        return AgentRegisterResponse(
            success=True,
            registration_id=registration_id,
            agent_id=card.agent_id,
            topics=topics,
            ttl=self._default_ttl,
        )

    async def handle_deregister(
        self, envelope: RegistryEnvelope
    ) -> AgentDeregisterResponse:
        """Process agent deregistration.

        Removes the agent record from storage, removes from group membership,
        and broadcasts an offline event.
        """
        agent_id = envelope.payload.get("agent_id")
        reason = envelope.payload.get("reason")

        if not agent_id:
            return AgentDeregisterResponse(
                success=False, error="agent_id is required"
            )

        # Remove agent from storage
        record = await self._storage.remove_agent(agent_id)
        if not record:
            return AgentDeregisterResponse(
                success=False, error=f"Agent '{agent_id}' not found"
            )

        # Remove from all groups
        for group_id in record.group_ids:
            await self._storage.remove_member_from_group(group_id, agent_id)

        # Unregister from WebhookEgress if agent uses HTTP transport
        if record.card.transport == "http" and self._egress:
            await self._egress.unregister_agent(agent_id)

        # Broadcast offline event
        event = AgentEventPayload(
            agent_id=agent_id,
            event="offline",
            reason=reason,
        )
        event_envelope = RegistryEnvelope(
            source="registry",
            message_type="event",
            action="event",
            resource_type="agent",
            payload=event.model_dump(),
        )
        await self._mq.publish(
            self._topics.agent_event_offline,
            event_envelope.model_dump_json().encode(),
        )

        logger.info("Agent '%s' deregistered (reason=%s)", agent_id, reason)

        return AgentDeregisterResponse(success=True)

    async def handle_discover(
        self, envelope: RegistryEnvelope
    ) -> AgentDiscoverResponse:
        """Process agent discovery.

        Filters agents by skills, status, and/or MAC address and returns
        matching records with total count.
        """
        filter_skills = envelope.payload.get("filter_skills")
        filter_status = envelope.payload.get("filter_status")
        filter_mac = envelope.payload.get("filter_mac")

        agents = await self._storage.filter_agents(
            skills=filter_skills,
            status=filter_status,
            mac=filter_mac,
        )

        return AgentDiscoverResponse(
            agents=[a.model_dump() for a in agents],
            total=len(agents),
        )
