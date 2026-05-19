"""Abstract base classes for message queue adapters.

Provides a backend-agnostic interface for MQ operations,
allowing the system to support multiple MQ backends (NATS, RabbitMQ, Kafka)
without changing core logic.
"""

from abc import ABC, abstractmethod
from typing import Callable

from agent_registry.models.config import MQConfig


class Subscription(ABC):
    """Abstract subscription handle.

    Represents an active subscription to a message queue subject.
    Implementations wrap the underlying MQ client's subscription object.
    """

    @abstractmethod
    async def unsubscribe(self) -> None:
        """Unsubscribe from the subject."""
        ...

    @abstractmethod
    async def drain(self) -> None:
        """Drain pending messages and unsubscribe."""
        ...


class MQAdapter(ABC):
    """Abstract message queue adapter interface.

    Provides a backend-agnostic interface for MQ operations,
    allowing the system to support multiple MQ backends.
    """

    @abstractmethod
    async def connect(self, config: MQConfig) -> None:
        """Connect to the message queue backend.

        Args:
            config: MQ connection configuration including url, credentials,
                    and stream settings.
        """
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from the message queue backend."""
        ...

    @abstractmethod
    def new_inbox(self) -> str:
        """Generate a unique inbox subject for request-reply."""
        ...

    @abstractmethod
    async def publish(self, subject: str, data: bytes) -> None:
        """Publish data to a subject.

        Args:
            subject: The subject/topic to publish to.
            data: The message payload as bytes.
        """
        ...

    @abstractmethod
    async def subscribe(
        self, subject: str, handler: Callable, *, durable: str | None = None
    ) -> Subscription:
        """Subscribe to a subject with a callback handler.

        Args:
            subject: The subject/topic to subscribe to.
            handler: A callable that receives message data when a message arrives.
            durable: Optional durable consumer name. When provided, uses a
                     durable JetStream consumer that tracks the last acknowledged
                     message, enabling incremental consumption (resume from where
                     it left off after restart).

        Returns:
            A Subscription handle that can be used to unsubscribe or drain.
        """
        ...

    @abstractmethod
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
        ...
