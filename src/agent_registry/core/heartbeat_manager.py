"""Heartbeat manager for Agent Registry.

Handles incoming heartbeat messages, runs periodic health checks to detect
offline agents (TTL exceeded), and removes stale agent records after the
configured cleanup_delay.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import HeartbeatConfig, TopicsConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import AgentEventPayload, AgentLoad
from agent_registry.mq.adapter import MQAdapter
from agent_registry.egress.webhook import WebhookEgress

logger = logging.getLogger(__name__)


class HeartbeatManager:
    """Monitors agent liveness via heartbeats and periodic health checks.

    Subscribes to the configured heartbeat subject on startup, updates agent
    last_seen/status/load on each heartbeat, and runs a background loop
    that marks agents offline when TTL is exceeded and removes records
    after cleanup_delay.
    """

    def __init__(
        self,
        mq: MQAdapter,
        storage: InMemoryStorage,
        config: HeartbeatConfig,
        egress: WebhookEgress | None = None,
        topics: TopicsConfig | None = None,
    ) -> None:
        self._mq = mq
        self._storage = storage
        self._config = config
        self._egress = egress
        self._topics = topics or TopicsConfig()
        self._check_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Subscribe to heartbeat subject and start the health check loop."""
        await self._mq.subscribe(self._topics.agent_heartbeat, self._on_heartbeat)
        self._check_task = asyncio.create_task(self._health_check_loop())
        logger.info("HeartbeatManager started (check_interval=%dms, ttl=%dms)", self._config.check_interval, self._config.ttl)

    async def stop(self) -> None:
        """Stop the health check loop."""
        if self._check_task:
            self._check_task.cancel()
            try:
                await self._check_task
            except asyncio.CancelledError:
                pass
            self._check_task = None
        logger.info("HeartbeatManager stopped")

    # ------------------------------------------------------------------
    # Heartbeat handling
    # ------------------------------------------------------------------

    async def _on_heartbeat(self, msg) -> None:
        """Callback for incoming heartbeat MQ messages."""
        try:
            envelope = RegistryEnvelope.model_validate_json(msg.data)

            # Discard expired messages from JetStream backlog
            if self._is_message_expired(envelope):
                return

            await self.handle_heartbeat(envelope, msg)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to process heartbeat message: %s", exc)

    def _is_message_expired(self, envelope: RegistryEnvelope) -> bool:
        """Check if a message is too old to process.

        Messages older than config.message_max_age are considered expired
        (stale from JetStream backlog after Registry restart).
        """
        now_ms = int(datetime.now(UTC).timestamp() * 1000)
        age_ms = now_ms - envelope.timestamp
        if age_ms > self._config.message_max_age:
            logger.debug(
                "Discarding expired heartbeat: source='%s' age=%dms (max=%dms)",
                envelope.source,
                age_ms,
                self._config.message_max_age,
            )
            return True
        return False

    async def handle_heartbeat(self, envelope: RegistryEnvelope, msg=None) -> None:
        """Process a heartbeat envelope: update last_seen, status, and load.

        After processing, sends an ack response to envelope.reply_to if present,
        allowing the agent to detect Registry liveness.

        Args:
            envelope: A RegistryEnvelope whose payload contains agent_id,
                      status, and optionally load information.
            msg: The raw MQ message (used as fallback for reply subject).
        """
        agent_id = envelope.payload.get("agent_id")
        status = envelope.payload.get("status")
        load_data = envelope.payload.get("load")

        if not agent_id:
            logger.debug("Heartbeat missing agent_id, ignoring")
            return

        record = await self._storage.get_agent(agent_id)
        if not record:
            logger.debug("Heartbeat for unknown agent %s, ignoring", agent_id)
            return

        # Update last_seen timestamp
        record.last_seen = datetime.now(UTC)

        # Update status if provided
        if status:
            record.card.status = status

        # Update load info if provided
        if load_data:
            record.load = AgentLoad(**load_data)

        await self._storage.put_agent(agent_id, record)
        logger.debug("Heartbeat processed for agent %s", agent_id)

        # Send ack response if reply_to is present
        reply_to = envelope.reply_to
        if not reply_to and msg:
            raw_reply = getattr(msg, "reply", None)
            if raw_reply and not raw_reply.startswith("$JS.ACK."):
                reply_to = raw_reply

        if reply_to:
            response_envelope = RegistryEnvelope(
                source="registry",
                request_id=envelope.request_id,
                message_type="res",
                action="heartbeat",
                resource_type="agent",
                payload={"agent_id": agent_id, "status": "ack"},
            )
            await self._mq.publish(
                reply_to, response_envelope.model_dump_json().encode()
            )
            logger.debug("Heartbeat ack sent to %s for agent %s", reply_to, agent_id)

    # ------------------------------------------------------------------
    # Periodic health check
    # ------------------------------------------------------------------

    async def _health_check_loop(self) -> None:
        """Periodically check agent health based on TTL and cleanup_delay."""
        while True:
            await asyncio.sleep(self._config.check_interval / 1000.0)
            await self._run_health_check()

    async def _run_health_check(self) -> None:
        """Single health check iteration.

        - Marks agents as offline when last_seen exceeds TTL.
        - Removes agent records when offline duration exceeds cleanup_delay.
        """
        now = datetime.now(UTC)
        agents = await self._storage.list_agents()

        ttl_delta = timedelta(milliseconds=self._config.ttl)
        cleanup_delta = timedelta(milliseconds=self._config.cleanup_delay)

        for record in agents:
            elapsed = now - record.last_seen

            if record.card.status != "offline" and elapsed > ttl_delta:
                # Mark agent offline
                record.card.status = "offline"
                await self._storage.put_agent(record.card.agent_id, record)
                logger.info(
                    "Agent %s marked offline (last_seen %s ago, ttl %dms)",
                    record.card.agent_id,
                    elapsed,
                    self._config.ttl,
                )

                # Broadcast offline event
                await self._broadcast_offline_event(record.card.agent_id)

            elif record.card.status == "offline" and elapsed > cleanup_delta:
                # Remove stale agent record
                await self._storage.remove_agent(record.card.agent_id)
                logger.info(
                    "Agent %s removed after cleanup_delay (%dms)",
                    record.card.agent_id,
                    self._config.cleanup_delay,
                )

                # Remove from all groups
                for group_id in record.group_ids:
                    await self._storage.remove_member_from_group(
                        group_id, record.card.agent_id
                    )

                # Unregister from WebhookEgress to prevent subscription leak
                if record.card.transport == "http" and self._egress:
                    await self._egress.unregister_agent(record.card.agent_id)

    async def _broadcast_offline_event(self, agent_id: str) -> None:
        """Broadcast an offline event for the given agent."""
        event = AgentEventPayload(
            agent_id=agent_id,
            event="offline",
            reason="heartbeat_timeout",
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
