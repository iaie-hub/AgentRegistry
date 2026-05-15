"""Tests for WebhookEgress."""

import json
from dataclasses import dataclass
from typing import Any, Callable, Optional
from unittest.mock import AsyncMock, patch
import uuid

import pytest

from agent_registry.core.storage import InMemoryStorage
from agent_registry.egress.webhook import WebhookEgress
from agent_registry.models.agent import AgentCard
from agent_registry.models.config import EgressConfig
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import TopicAssignment
from agent_registry.models.records import AgentPermissions, AgentRecord
from agent_registry.mq.adapter import MQAdapter, Subscription


# ---------------------------------------------------------------------------
# Mocks
# ---------------------------------------------------------------------------


class FakeSubscription(Subscription):
    def __init__(self) -> None:
        self.unsubscribed = False

    async def unsubscribe(self) -> None:
        self.unsubscribed = True

    async def drain(self) -> None:
        pass


class FakeMQAdapter(MQAdapter):
    """Fake MQ adapter that records published messages and subscriptions."""

    def __init__(self) -> None:
        self.published: list[tuple[str, bytes]] = []
        self.subscriptions: dict[str, Callable] = {}
        self._subs: list[FakeSubscription] = []

    async def connect(self, config: Any) -> None:
        pass

    async def disconnect(self) -> None:
        pass

    async def publish(self, subject: str, data: bytes) -> None:
        self.published.append((subject, data))

    async def subscribe(self, subject: str, handler: Callable) -> Subscription:
        self.subscriptions[subject] = handler
        sub = FakeSubscription()
        self._subs.append(sub)
        return sub

    async def request(self, subject: str, data: bytes, timeout: float = 5.0) -> bytes:
        return b"{}"

    def new_inbox(self) -> str:
        return f"_INBOX.{uuid.uuid4().hex}"


@dataclass
class FakeMsg:
    """Simulates a NATS message with .data, .subject, and .reply attributes."""

    data: bytes
    subject: str = "a2a.agent.unicast.test-agent"
    reply: Optional[str] = None


class FakeHTTPResponse:
    """Simulates an httpx Response."""

    def __init__(self, status_code: int, content: bytes = b"") -> None:
        self.status_code = status_code
        self.content = content


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mq() -> FakeMQAdapter:
    return FakeMQAdapter()


@pytest.fixture
def storage() -> InMemoryStorage:
    return InMemoryStorage()


@pytest.fixture
def config() -> EgressConfig:
    return EgressConfig(
        enabled=True,
        max_retries=3,
        retry_backoff=[0, 0, 0],  # No actual delay in tests
        request_timeout=5,
    )


@pytest.fixture
def egress(mq: FakeMQAdapter, storage: InMemoryStorage, config: EgressConfig) -> WebhookEgress:
    return WebhookEgress(mq=mq, storage=storage, config=config)


def _make_agent_record(agent_id: str = "http-agent") -> AgentRecord:
    card = AgentCard(
        name="HTTP Agent",
        description="A test HTTP agent",
        version="1.0.0",
        url="http://localhost:8080/a2a",
        agent_id=agent_id,
        mac="AA:BB:CC:DD:EE:01",
        transport="http",
        endpoint="http://localhost:8080/task",
        status="online",
    )
    return AgentRecord(
        registration_id=f"reg-{agent_id}",
        card=card,
        topics=TopicAssignment(
            unicast=f"a2a.agent.unicast.{agent_id}",
            multicast=[],
            broadcast="a2a.agent.broadcast.all",
        ),
        ttl=30000,
    )


def _make_envelope_msg(
    source: str = "sender-agent",
    reply: Optional[str] = "_INBOX.reply123",
) -> FakeMsg:
    envelope = RegistryEnvelope(
        source=source,
        action="task",
        resource_type="agent",
        payload={"task": "do_something"},
    )
    return FakeMsg(
        data=envelope.model_dump_json().encode(),
        subject="a2a.agent.unicast.http-agent",
        reply=reply,
    )


# ---------------------------------------------------------------------------
# Start / Stop Tests
# ---------------------------------------------------------------------------


class TestStartStop:
    async def test_start_creates_client(self, egress: WebhookEgress):
        await egress.start()
        assert egress._client is not None
        await egress.stop()

    async def test_stop_closes_client(self, egress: WebhookEgress):
        await egress.start()
        await egress.stop()
        assert egress._client is None

    async def test_stop_unsubscribes_all(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()
        await egress.register_agent(
            "agent-1", "http://localhost:8080/task", "a2a.agent.unicast.agent-1"
        )
        await egress.stop()
        # Subscription should be unsubscribed
        assert mq._subs[0].unsubscribed is True
        assert len(egress._subscriptions) == 0


# ---------------------------------------------------------------------------
# Register / Unregister Agent Tests
# ---------------------------------------------------------------------------


class TestRegisterUnregister:
    async def test_register_agent_subscribes_to_topic(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()
        await egress.register_agent(
            "http-agent", "http://localhost:8080/task", "a2a.agent.unicast.http-agent"
        )
        assert "a2a.agent.unicast.http-agent" in mq.subscriptions
        assert "http-agent" in egress._subscriptions
        await egress.stop()

    async def test_unregister_agent_unsubscribes(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()
        await egress.register_agent(
            "http-agent", "http://localhost:8080/task", "a2a.agent.unicast.http-agent"
        )
        await egress.unregister_agent("http-agent")
        assert "http-agent" not in egress._subscriptions
        assert mq._subs[0].unsubscribed is True
        await egress.stop()

    async def test_unregister_nonexistent_agent_is_noop(
        self, egress: WebhookEgress
    ):
        await egress.start()
        # Should not raise
        await egress.unregister_agent("nonexistent")
        await egress.stop()


# ---------------------------------------------------------------------------
# Forward Message Tests
# ---------------------------------------------------------------------------


class TestForwardMessage:
    async def test_2xx_forwards_response_to_reply(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()

        response_body = b'{"result": "ok"}'
        fake_response = FakeHTTPResponse(200, response_body)

        with patch.object(
            egress._client, "post", new_callable=AsyncMock, return_value=fake_response
        ):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should publish response to reply subject
        assert len(mq.published) == 1
        subject, data = mq.published[0]
        assert subject == "_INBOX.reply123"
        assert data == response_body
        await egress.stop()

    async def test_2xx_no_reply_when_no_reply_subject(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()

        fake_response = FakeHTTPResponse(200, b'{"result": "ok"}')

        with patch.object(
            egress._client, "post", new_callable=AsyncMock, return_value=fake_response
        ):
            msg = _make_envelope_msg(reply=None)
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should not publish anything
        assert len(mq.published) == 0
        await egress.stop()

    async def test_4xx_returns_error_no_retry(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()

        fake_response = FakeHTTPResponse(404, b"Not Found")
        mock_post = AsyncMock(return_value=fake_response)

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should only call once (no retry)
        assert mock_post.call_count == 1

        # Should publish error to reply subject
        assert len(mq.published) == 1
        subject, data = mq.published[0]
        assert subject == "_INBOX.reply123"
        error_envelope = json.loads(data)
        assert error_envelope["payload"]["success"] is False
        assert "404" in error_envelope["payload"]["error"]
        await egress.stop()

    async def test_5xx_retries_and_marks_offline(
        self, egress: WebhookEgress, mq: FakeMQAdapter, storage: InMemoryStorage
    ):
        await egress.start()

        # Store agent record so it can be marked offline
        record = _make_agent_record("http-agent")
        await storage.put_agent("http-agent", record)

        fake_response = FakeHTTPResponse(500, b"Internal Server Error")
        mock_post = AsyncMock(return_value=fake_response)

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should retry max_retries + 1 times total (4 attempts with max_retries=3)
        assert mock_post.call_count == 4

        # Should mark agent offline
        updated_record = await storage.get_agent("http-agent")
        assert updated_record.card.status == "offline"

        # Should broadcast offline event
        offline_events = [
            (s, d)
            for s, d in mq.published
            if s == "registry.agent.event.offline"
        ]
        assert len(offline_events) == 1
        event_data = json.loads(offline_events[0][1])
        assert event_data["payload"]["agent_id"] == "http-agent"
        assert event_data["payload"]["reason"] == "webhook_unreachable"
        await egress.stop()

    async def test_connection_error_retries_and_marks_offline(
        self, egress: WebhookEgress, mq: FakeMQAdapter, storage: InMemoryStorage
    ):
        await egress.start()

        record = _make_agent_record("http-agent")
        await storage.put_agent("http-agent", record)

        import httpx

        mock_post = AsyncMock(side_effect=httpx.ConnectError("Connection refused"))

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should retry max_retries + 1 times total
        assert mock_post.call_count == 4

        # Should mark agent offline
        updated_record = await storage.get_agent("http-agent")
        assert updated_record.card.status == "offline"
        await egress.stop()

    async def test_timeout_error_retries(
        self, egress: WebhookEgress, mq: FakeMQAdapter, storage: InMemoryStorage
    ):
        await egress.start()

        record = _make_agent_record("http-agent")
        await storage.put_agent("http-agent", record)

        import httpx

        mock_post = AsyncMock(side_effect=httpx.TimeoutException("Timeout"))

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply=None)
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should retry max_retries + 1 times total
        assert mock_post.call_count == 4
        await egress.stop()

    async def test_headers_include_registry_metadata(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()

        fake_response = FakeHTTPResponse(200, b"ok")
        mock_post = AsyncMock(return_value=fake_response)

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Verify headers
        call_kwargs = mock_post.call_args
        headers = call_kwargs.kwargs.get("headers") or call_kwargs[1].get("headers")
        assert "X-Registry-Message-Id" in headers
        assert headers["X-Registry-Source"] == "sender-agent"
        assert headers["X-Registry-Topic"] == "a2a.agent.unicast.http-agent"
        assert headers["X-Registry-Reply-To"] == "_INBOX.reply123"
        assert headers["Content-Type"] == "application/json"
        await egress.stop()

    async def test_no_reply_to_header_when_no_reply(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        await egress.start()

        fake_response = FakeHTTPResponse(200, b"ok")
        mock_post = AsyncMock(return_value=fake_response)

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply=None)
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        call_kwargs = mock_post.call_args
        headers = call_kwargs.kwargs.get("headers") or call_kwargs[1].get("headers")
        assert "X-Registry-Reply-To" not in headers
        await egress.stop()

    async def test_5xx_then_2xx_succeeds(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        """Test that a 5xx followed by a 2xx on retry succeeds."""
        await egress.start()

        responses = [
            FakeHTTPResponse(503, b"Service Unavailable"),
            FakeHTTPResponse(200, b'{"result": "ok"}'),
        ]
        mock_post = AsyncMock(side_effect=responses)

        with patch.object(egress._client, "post", mock_post):
            msg = _make_envelope_msg(reply="_INBOX.reply123")
            await egress._forward_message(
                "http-agent", "http://localhost:8080/task", msg
            )

        # Should have called twice (first 503, then 200)
        assert mock_post.call_count == 2

        # Should forward the successful response
        assert len(mq.published) == 1
        subject, data = mq.published[0]
        assert subject == "_INBOX.reply123"
        assert data == b'{"result": "ok"}'
        await egress.stop()

    async def test_forward_with_no_client_is_noop(
        self, egress: WebhookEgress, mq: FakeMQAdapter
    ):
        """If client is not started, forward should be a no-op."""
        msg = _make_envelope_msg()
        await egress._forward_message(
            "http-agent", "http://localhost:8080/task", msg
        )
        assert len(mq.published) == 0
