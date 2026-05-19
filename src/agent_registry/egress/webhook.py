"""Webhook egress component for bridging MQ messages to HTTP-only agents.

When an agent registers with transport="http", the WebhookEgress subscribes
to that agent's unicast topic and forwards incoming MQ messages as HTTP POST
requests to the agent's declared endpoint. Responses are relayed back to the
original sender's reply subject.

Implements retry logic with exponential backoff for 5xx errors and connection
failures, and marks agents offline when all retries are exhausted.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from agent_registry.core.storage import InMemoryStorage
from agent_registry.models.config import EgressConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import AgentEventPayload
from agent_registry.mq.adapter import MQAdapter, Subscription

logger = logging.getLogger(__name__)


class WebhookEgress:
    """Bridges MQ messages to HTTP-only agents via webhook POST requests.

    For each HTTP agent, subscribes to its unicast topic and forwards
    messages as HTTP POST with Registry headers. Handles retries, error
    responses, and marks agents offline when unreachable.
    """

    def __init__(
        self, mq: MQAdapter, storage: InMemoryStorage, config: EgressConfig
    ) -> None:
        self._mq = mq
        self._storage = storage
        self._config = config
        self._client: httpx.AsyncClient | None = None
        self._subscriptions: dict[str, Subscription] = {}  # agent_id -> subscription

    async def start(self) -> None:
        """Initialize the HTTP client."""
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._config.request_timeout)
        )

    async def stop(self) -> None:
        """Close the HTTP client and unsubscribe from all topics."""
        if self._client:
            await self._client.aclose()
            self._client = None
        for sub in self._subscriptions.values():
            await sub.unsubscribe()
        self._subscriptions.clear()

    async def register_agent(
        self, agent_id: str, endpoint: str, unicast_topic: str
    ) -> None:
        """Subscribe to an HTTP agent's unicast topic to forward messages.

        Called when an agent with transport="http" registers.

        Args:
            agent_id: The unique identifier of the HTTP agent.
            endpoint: The HTTP endpoint URL to forward messages to.
            unicast_topic: The agent's unicast MQ topic to subscribe to.
        """

        async def handler(msg: Any) -> None:
            await self._forward_message(agent_id, endpoint, msg)

        sub = await self._mq.subscribe(unicast_topic, handler)
        self._subscriptions[agent_id] = sub
        logger.info(
            "WebhookEgress: subscribed to %s for agent %s",
            unicast_topic,
            agent_id,
        )

    async def unregister_agent(self, agent_id: str) -> None:
        """Unsubscribe from an HTTP agent's unicast topic.

        Args:
            agent_id: The unique identifier of the agent to unregister.
        """
        sub = self._subscriptions.pop(agent_id, None)
        if sub:
            await sub.unsubscribe()
            logger.info("WebhookEgress: unsubscribed agent %s", agent_id)

    async def _forward_message(
        self, agent_id: str, endpoint: str, msg: Any
    ) -> None:
        """Forward an MQ message to the HTTP agent's endpoint.

        Attempts delivery with retries for 5xx and connection errors.
        On 2xx, forwards response body back to the reply subject.
        On 4xx, returns error to sender without retry.
        On exhausted retries, marks agent offline.

        Args:
            agent_id: The target agent's identifier.
            endpoint: The HTTP endpoint to POST to.
            msg: The raw MQ message object (has .data, .subject, .reply attrs).
        """
        if not self._client:
            return

        # Parse the envelope for headers
        envelope: RegistryEnvelope | None = None
        try:
            envelope = RegistryEnvelope.model_validate_json(msg.data)
        except Exception:
            envelope = None

        headers: dict[str, str] = {
            "Content-Type": "application/json",
        }
        if envelope:
            headers["X-Registry-Message-Id"] = envelope.message_id
            headers["X-Registry-Source"] = envelope.source
        headers["X-Registry-Topic"] = (
            msg.subject if hasattr(msg, "subject") else ""
        )
        if hasattr(msg, "reply") and msg.reply:
            headers["X-Registry-Reply-To"] = msg.reply

        # Attempt delivery with retries
        for attempt in range(self._config.max_retries + 1):
            try:
                response = await self._client.post(
                    endpoint,
                    content=msg.data,
                    headers=headers,
                )

                if 200 <= response.status_code < 300:
                    # Success: forward response body back to reply subject
                    if hasattr(msg, "reply") and msg.reply:
                        await self._mq.publish(msg.reply, response.content)
                    return

                elif 400 <= response.status_code < 500:
                    # 4xx: do not retry, return error to sender
                    if hasattr(msg, "reply") and msg.reply:
                        error_payload: dict[str, Any] = {
                            "success": False,
                            "error": (
                                f"Webhook delivery failed with "
                                f"HTTP {response.status_code}"
                            ),
                        }
                        error_envelope = RegistryEnvelope(
                            source="registry",
                            request_id=None,
                            message_type="res",
                            action="webhook_error",
                            resource_type="agent",
                            payload=error_payload,
                        )
                        await self._mq.publish(
                            msg.reply,
                            error_envelope.model_dump_json().encode(),
                        )
                    return

                elif response.status_code >= 500:
                    # 5xx: retry with backoff
                    if attempt < self._config.max_retries:
                        backoff = self._config.retry_backoff[
                            min(attempt, len(self._config.retry_backoff) - 1)
                        ]
                        await asyncio.sleep(backoff)
                    continue

            except (httpx.ConnectError, httpx.TimeoutException):
                # Connection failure: retry with backoff
                if attempt < self._config.max_retries:
                    backoff = self._config.retry_backoff[
                        min(attempt, len(self._config.retry_backoff) - 1)
                    ]
                    await asyncio.sleep(backoff)
                continue

        # All retries exhausted: mark agent offline
        await self._mark_agent_offline(agent_id)

    async def _mark_agent_offline(self, agent_id: str) -> None:
        """Mark an agent as offline and broadcast an offline event.

        Args:
            agent_id: The agent to mark offline.
        """
        record = await self._storage.get_agent(agent_id)
        if record:
            record.card.status = "offline"
            await self._storage.put_agent(agent_id, record)

        # Broadcast offline event
        event = AgentEventPayload(
            agent_id=agent_id,
            event="offline",
            reason="webhook_unreachable",
        )
        event_envelope = RegistryEnvelope(
            source="registry",
            message_type="event",
            action="event",
            resource_type="agent",
            payload=event.model_dump(),
        )
        await self._mq.publish(
            "registry.agent.event.offline",
            event_envelope.model_dump_json().encode(),
        )
        logger.warning(
            "Agent %s marked offline: webhook endpoint unreachable", agent_id
        )
