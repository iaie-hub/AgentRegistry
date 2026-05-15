"""Message dispatch service for sending messages to a2a topics.

Encapsulates the logic for publishing fire-and-forget messages to one or
more a2a topics via the MQ adapter. Agent replies are not awaited here;
they will be delivered via WebSocket in a future implementation.
"""

from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import (
    MessageSendRequest,
    MessageSendResponse,
    TopicSendResult,
)
from agent_registry.mq.adapter import MQAdapter


class MessageService:
    """Publishes messages to a2a topics on behalf of the Registry Console.

    Each topic is published independently. Results are collected per-topic
    so the caller can report partial failures.
    """

    def __init__(self, mq: MQAdapter) -> None:
        self._mq = mq

    async def send(self, req: MessageSendRequest) -> MessageSendResponse:
        """Publish *req.content* to every topic listed in *req.topics*.

        Content is normalised to a dict before being embedded in the
        RegistryEnvelope so the payload is always JSON-safe.

        Args:
            req: Validated send request containing topics, content, and source.

        Returns:
            MessageSendResponse with a per-topic TopicSendResult list.
        """
        # Normalise content: plain strings become {"text": "..."}
        content = (
            req.content
            if isinstance(req.content, dict)
            else {"text": req.content}
        )

        results: list[TopicSendResult] = []

        for topic in req.topics:
            envelope = RegistryEnvelope(
                source=req.source,
                message_type="req",
                action="send",
                resource_type="message",
                payload={
                    "topic": topic,
                    "content": content,
                },
            )
            try:
                await self._mq.publish(topic, envelope.model_dump_json().encode())
                results.append(TopicSendResult(topic=topic, success=True))
            except Exception as exc:
                results.append(
                    TopicSendResult(
                        topic=topic,
                        success=False,
                        error=str(exc),
                        code="MQ_PUBLISH_ERROR",
                    )
                )

        return MessageSendResponse(results=results)
