"""NATS JetStream implementation of the MQ adapter interface."""

from typing import Callable

import structlog

import nats
from nats.aio.client import Client as NATSClient
from nats.js import JetStreamContext

from agent_registry.models.config import MQConfig
from agent_registry.mq.adapter import MQAdapter, Subscription


class NatsSubscription(Subscription):
    """NATS subscription wrapper implementing the Subscription interface."""

    def __init__(self, sub) -> None:
        self._sub = sub

    async def unsubscribe(self) -> None:
        """Unsubscribe from the subject."""
        await self._sub.unsubscribe()

    async def drain(self) -> None:
        """Drain pending messages and unsubscribe."""
        await self._sub.drain()


class NatsJetStreamAdapter(MQAdapter):
    """NATS JetStream implementation of MQAdapter.

    Provides publish/subscribe/request-reply operations backed by
    NATS JetStream for durable message delivery.

    When a durable_name is configured in StreamConfig, subscriptions use
    JetStream durable consumers that track the last acknowledged message,
    enabling incremental consumption (resume from last processed position
    after restart).
    """

    def __init__(self) -> None:
        self._nc: NATSClient | None = None
        self._js: JetStreamContext | None = None
        self._durable_name: str | None = None

    async def connect(self, config: MQConfig) -> None:
        """Connect to NATS and create/update the JetStream stream.

        Args:
            config: MQ connection configuration including url, credentials,
                    and stream settings.
        """
        logger = structlog.get_logger("registry.mq")

        # Log NATS configuration for debugging connection issues
        logger.info(
            "nats_connect_config",
            url=config.url,
            stream_name=config.stream.name,
            stream_subjects=config.stream.subjects,
            stream_retention=config.stream.retention,
            stream_max_age=config.stream.max_age,
            durable_name=config.stream.durable_name,
            has_token=bool(config.credentials and config.credentials.token),
            has_user_pass=bool(
                config.credentials
                and config.credentials.user
                and config.credentials.password
            ),
        )

        options: dict = {"servers": config.url}

        if config.credentials:
            if config.credentials.token:
                options["token"] = config.credentials.token
            if config.credentials.user and config.credentials.password:
                options["user"] = config.credentials.user
                options["password"] = config.credentials.password

        logger.info("nats_connecting", servers=options["servers"])
        try:
            self._nc = await nats.connect(**options)
        except Exception as e:
            logger.error(
                "nats_connect_failed",
                url=config.url,
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

        logger.info("nats_connected", url=config.url)
        self._js = self._nc.jetstream()

        # Store durable name from config for use in subscribe
        self._durable_name = config.stream.durable_name

        # Create or update the JetStream stream with configured subjects
        await self._js.add_stream(
            name=config.stream.name,
            subjects=config.stream.subjects,
            retention=config.stream.retention,
            max_age=config.stream.max_age,
        )
        logger.info(
            "nats_stream_ready",
            stream=config.stream.name,
            subjects=config.stream.subjects,
        )

    async def publish(self, subject: str, data: bytes) -> None:
        """Publish data to a subject.

        Uses JetStream publish for stream subjects, and core NATS publish
        for reply/internal subjects (e.g. _INBOX.*, $JS.ACK.*) that are
        not part of any JetStream stream.

        Args:
            subject: The subject/topic to publish to.
            data: The message payload as bytes.

        Raises:
            RuntimeError: If not connected to NATS.
        """
        if self._nc is None or self._js is None:
            raise RuntimeError("Not connected to NATS")

        logger = structlog.get_logger("registry.mq")
        logger.info(
            "mq_publish",
            subject=subject,
            data=data.decode('utf-8', errors='replace')
        )

        # Reply subjects and JetStream internal subjects are not in the stream,
        # so use core NATS publish for them.
        #
        # For stream subjects we also use core NATS publish (nc.publish) rather
        # than js.publish.  js.publish internally does a request/reply to get a
        # stream ACK; when called from inside a JetStream subscription callback
        # that request can deadlock or raise NoRespondersError because the NATS
        # client's internal dispatcher is already occupied.  Core publish is
        # fire-and-forget and avoids that re-entrancy problem.  The stream still
        # receives the message because the subject matches its filter — the only
        # difference is we don't wait for the server ACK.
        await self._nc.publish(subject, data)

    async def subscribe(
        self, subject: str, handler: Callable, *, durable: str | None = None
    ) -> Subscription:
        """Subscribe to a subject with a callback handler.

        When a durable name is provided (either via parameter or from config),
        uses a JetStream durable push consumer that persists its position.
        This enables incremental consumption: after a restart, the consumer
        resumes from the last acknowledged message rather than replaying
        all history or only receiving new messages.

        When no durable name is available, falls back to a core NATS
        subscription for lightweight pub/sub.

        Args:
            subject: The subject/topic to subscribe to.
            handler: A callable that receives messages when they arrive.
            durable: Optional durable consumer name override. If not provided,
                     uses the durable_name from stream config.

        Returns:
            A NatsSubscription handle for unsubscribe/drain.

        Raises:
            RuntimeError: If not connected to NATS.
        """
        if self._nc is None:
            raise RuntimeError("Not connected to NATS")

        logger = structlog.get_logger("registry.mq")

        # Determine effective durable name: explicit param > config
        # Each subject needs a unique durable consumer name, so derive one
        # from the base name + sanitized subject (e.g. "registry-consumer-registry-agent-register")
        base_durable = durable or self._durable_name
        if base_durable:
            safe_subject = subject.replace(".", "-").replace(">", "all").replace("*", "wild")
            effective_durable = f"{base_durable}-{safe_subject}"
        else:
            effective_durable = None

        async def logging_handler(msg):
            logger.info(
                "mq_received",
                subject=msg.subject,
                reply_to=getattr(msg, 'reply', None),
                data=msg.data.decode('utf-8', errors='replace')
            )
            await handler(msg)
            # Acknowledge the message for durable consumers
            if effective_durable and hasattr(msg, 'ack'):
                await msg.ack()

        if effective_durable and self._js is not None:
            # Use JetStream durable push consumer for incremental consumption.
            # First try to subscribe normally (creates the consumer if it doesn't
            # exist). If the consumer already exists and is bound to a previous
            # subscription (e.g. after a crash/restart), bind to it instead.
            from nats.js.api import ConsumerConfig, DeliverPolicy
            consumer_config = ConsumerConfig(
                durable_name=effective_durable,
                deliver_policy=DeliverPolicy.NEW,
                ack_policy="explicit",
                filter_subject=subject,
            )
            try:
                sub = await self._js.subscribe(
                    subject,
                    cb=logging_handler,
                    durable=effective_durable,
                    manual_ack=True,
                    config=consumer_config,
                )
            except Exception as e:
                if "already bound" in str(e).lower():
                    # Consumer exists from a previous run — bind to it directly.
                    sub = await self._js.subscribe(
                        subject,
                        cb=logging_handler,
                        durable=effective_durable,
                        manual_ack=True,
                        bind=True,
                    )
                    logger.info(
                        "mq_subscribe_durable_rebound",
                        subject=subject,
                        durable=effective_durable,
                    )
                else:
                    raise
            logger.info(
                "mq_subscribe_durable",
                subject=subject,
                durable=effective_durable,
            )
        else:
            # Fallback to core NATS subscription (no durability)
            sub = await self._nc.subscribe(subject, cb=logging_handler)
            logger.info(
                "mq_subscribe",
                subject=subject,
            )

        return NatsSubscription(sub)

    async def _is_puback(self, data: bytes) -> bool:
        """Check if the data looks like a JetStream PubAck."""
        import json
        try:
            d = json.loads(data)
            return "stream" in d and "seq" in d
        except:
            return False

    async def request(
        self, subject: str, data: bytes, timeout: float = 5.0, reply_to: str | None = None
    ) -> bytes:
        """Perform a request-reply operation with timeout.

        Args:
            subject: The subject to send the request to.
            data: The request payload as bytes.
            timeout: Maximum time in seconds to wait for a reply.
            reply_to: Optional explicit reply subject to use. If not provided,
                      a temporary inbox will be created.

        Returns:
            The reply payload as bytes.

        Raises:
            TimeoutError: If no reply is received within the timeout period.
        """
        if self._nc is None:
            raise RuntimeError("Not connected to NATS")

        import asyncio
        logger = structlog.get_logger("registry.mq")
        logger.info(
            "mq_request",
            subject=subject,
            data=data.decode('utf-8', errors='replace')
        )

        # Use provided reply_to or create a new inbox
        inbox = reply_to or self._nc.new_inbox()
        sub = await self._nc.subscribe(inbox)
        
        try:
            # Publish with the inbox as reply subject
            await self._nc.publish(subject, data, reply=inbox)
            
            # Wait for messages on the inbox
            start_time = asyncio.get_event_loop().time()
            while True:
                remaining = timeout - (asyncio.get_event_loop().time() - start_time)
                if remaining <= 0:
                    raise asyncio.TimeoutError
                
                msg = await sub.next_msg(timeout=remaining)
                
                # If it's a PubAck, ignore and keep waiting
                if await self._is_puback(msg.data):
                    logger.debug("mq_request_skip_puback", subject=subject)
                    continue
                    
                # It's the real response
                logger.info(
                    "mq_request_reply",
                    subject=subject,
                    data=msg.data.decode('utf-8', errors='replace')
                )
                return msg.data
        finally:
            await sub.unsubscribe()

    def new_inbox(self) -> str:
        """Generate a unique NATS inbox subject."""
        if self._nc is None:
            raise RuntimeError("Not connected to NATS")
        return self._nc.new_inbox()

    async def disconnect(self) -> None:
        """Drain the connection and close it cleanly."""
        if self._nc:
            await self._nc.drain()
            self._nc = None
            self._js = None
