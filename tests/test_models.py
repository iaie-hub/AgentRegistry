"""Unit tests for data models: AgentCard, RegistryEnvelope, HeartbeatMessage, TopicAssignment."""

import pytest
from pydantic import ValidationError

from agent_registry.models.agent import AgentCard, AgentCapabilities, AgentSkill
from agent_registry.models.envelope import RegistryEnvelope
from agent_registry.models.messages import HeartbeatMessage, TopicAssignment


# ---------------------------------------------------------------------------
# AgentCard validation
# ---------------------------------------------------------------------------


class TestAgentCard:
    """Tests for AgentCard Pydantic model validation."""

    def _valid_card_kwargs(self, **overrides):
        base = {
            "name": "Test Agent",
            "description": "A test agent",
            "version": "1.0.0",
            "url": "nats://a2a.agent.unicast.test",
            "agent_id": "test-agent",
            "mac": "AA:BB:CC:DD:EE:01",
            "transport": "mq",
        }
        base.update(overrides)
        return base

    def test_valid_mq_agent(self):
        card = AgentCard(**self._valid_card_kwargs())
        assert card.agent_id == "test-agent"
        assert card.transport == "mq"
        assert card.endpoint is None

    def test_valid_http_agent(self):
        card = AgentCard(
            **self._valid_card_kwargs(
                transport="http",
                endpoint="http://localhost:8080/task",
            )
        )
        assert card.transport == "http"
        assert card.endpoint == "http://localhost:8080/task"

    def test_http_agent_requires_endpoint(self):
        with pytest.raises(ValidationError, match="endpoint"):
            AgentCard(**self._valid_card_kwargs(transport="http"))

    def test_http_agent_endpoint_must_be_url(self):
        with pytest.raises(ValidationError, match="http://"):
            AgentCard(
                **self._valid_card_kwargs(
                    transport="http", endpoint="not-a-url"
                )
            )

    @pytest.mark.parametrize("field", ["name", "description", "version", "url", "agent_id", "mac"])
    def test_non_empty_string_fields(self, field):
        with pytest.raises(ValidationError, match="non-empty"):
            AgentCard(**self._valid_card_kwargs(**{field: ""}))

    @pytest.mark.parametrize("field", ["name", "description", "version", "url", "agent_id", "mac"])
    def test_whitespace_only_fields_rejected(self, field):
        with pytest.raises(ValidationError, match="non-empty"):
            AgentCard(**self._valid_card_kwargs(**{field: "   "}))

    def test_mq_agent_null_endpoint_accepted(self):
        card = AgentCard(**self._valid_card_kwargs(transport="mq", endpoint=None))
        assert card.endpoint is None

    def test_invalid_transport_type(self):
        with pytest.raises(ValidationError):
            AgentCard(**self._valid_card_kwargs(transport="grpc"))

    def test_invalid_status(self):
        with pytest.raises(ValidationError):
            AgentCard(**self._valid_card_kwargs(status="unknown"))

    def test_valid_status_values(self):
        for status in ("online", "idle", "busy", "offline"):
            card = AgentCard(**self._valid_card_kwargs(status=status))
            assert card.status == status


# ---------------------------------------------------------------------------
# RegistryEnvelope validation
# ---------------------------------------------------------------------------


class TestRegistryEnvelope:
    """Tests for RegistryEnvelope Pydantic model validation."""

    def _valid_envelope_kwargs(self, **overrides):
        base = {
            "source": "test-agent",
            "action": "register",
            "resource_type": "agent",
            "payload": {"key": "value"},
        }
        base.update(overrides)
        return base

    def test_valid_envelope(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs())
        assert env.source == "test-agent"
        assert env.message_id  # auto-generated UUID
        assert env.request_id  # auto-generated UUID
        assert env.message_type == "req"  # default

    @pytest.mark.parametrize("field", ["source", "action", "resource_type"])
    def test_non_empty_required_fields(self, field):
        with pytest.raises(ValidationError, match="non-empty"):
            RegistryEnvelope(**self._valid_envelope_kwargs(**{field: ""}))

    @pytest.mark.parametrize("field", ["source", "action", "resource_type"])
    def test_whitespace_only_rejected(self, field):
        with pytest.raises(ValidationError, match="non-empty"):
            RegistryEnvelope(**self._valid_envelope_kwargs(**{field: "  "}))

    def test_message_id_auto_generated(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs())
        assert len(env.message_id) == 36  # UUID format

    def test_explicit_message_id_empty_rejected(self):
        with pytest.raises(ValidationError, match="non-empty"):
            RegistryEnvelope(**self._valid_envelope_kwargs(message_id=""))

    def test_message_type_res(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs(message_type="res"))
        assert env.message_type == "res"

    def test_message_type_event(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs(message_type="event"))
        assert env.message_type == "event"
        assert env.request_id is not None  # auto-generated UUID for each event

    def test_request_id_propagated_to_response(self):
        """Simulate req → res: response copies request_id from request."""
        req = RegistryEnvelope(**self._valid_envelope_kwargs())
        res = RegistryEnvelope(
            source="registry",
            request_id=req.request_id,
            message_type="res",
            action=req.action,
            resource_type=req.resource_type,
            payload={"success": True},
        )
        assert res.request_id == req.request_id
        assert res.message_id != req.message_id  # each message has its own ID

    def test_invalid_message_type_rejected(self):
        with pytest.raises(ValidationError):
            RegistryEnvelope(**self._valid_envelope_kwargs(message_type="unknown"))

    def test_session_field_defaults_to_none(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs())
        assert env.session is None

    def test_session_field_accepts_valid_session_key(self):
        env = RegistryEnvelope(
            **self._valid_envelope_kwargs(
                session="agent:agent-001:group:550e8400-e29b-41d4-a716-446655440000"
            )
        )
        assert env.session == "agent:agent-001:group:550e8400-e29b-41d4-a716-446655440000"

    def test_session_field_accepts_null(self):
        env = RegistryEnvelope(**self._valid_envelope_kwargs(session=None))
        assert env.session is None

    def test_session_field_round_trip_serialization(self):
        session_key = "agent:orchestrator:group:abc12345-def6-7890-abcd-ef1234567890"
        env = RegistryEnvelope(**self._valid_envelope_kwargs(session=session_key))
        json_bytes = env.model_dump_json().encode()
        restored = RegistryEnvelope.model_validate_json(json_bytes)
        assert restored.session == session_key


# ---------------------------------------------------------------------------
# HeartbeatMessage validation
# ---------------------------------------------------------------------------


class TestHeartbeatMessage:
    """Tests for HeartbeatMessage Pydantic model validation."""

    def test_valid_heartbeat(self):
        hb = HeartbeatMessage(agent_id="agent-1", status="online")
        assert hb.agent_id == "agent-1"
        assert hb.status == "online"

    def test_empty_agent_id_rejected(self):
        with pytest.raises(ValidationError, match="non-empty"):
            HeartbeatMessage(agent_id="", status="online")

    def test_whitespace_agent_id_rejected(self):
        with pytest.raises(ValidationError, match="non-empty"):
            HeartbeatMessage(agent_id="   ", status="online")

    def test_invalid_status_rejected(self):
        with pytest.raises(ValidationError):
            HeartbeatMessage(agent_id="agent-1", status="unknown")

    def test_valid_status_values(self):
        for status in ("online", "idle", "busy", "offline"):
            hb = HeartbeatMessage(agent_id="agent-1", status=status)
            assert hb.status == status


# ---------------------------------------------------------------------------
# TopicAssignment validation
# ---------------------------------------------------------------------------


class TestTopicAssignment:
    """Tests for TopicAssignment Pydantic model validation."""

    def test_valid_assignment(self):
        ta = TopicAssignment(
            unicast="a2a.agent.unicast.test",
            multicast=["a2a.agent.group.grp-abc"],
            broadcast="a2a.agent.broadcast.all",
        )
        assert ta.unicast == "a2a.agent.unicast.test"

    def test_empty_unicast_rejected(self):
        with pytest.raises(ValidationError, match="unicast"):
            TopicAssignment(
                unicast="",
                multicast=["a2a.agent.group.grp-abc"],
                broadcast="a2a.agent.broadcast.all",
            )

    def test_empty_broadcast_rejected(self):
        with pytest.raises(ValidationError, match="broadcast"):
            TopicAssignment(
                unicast="a2a.agent.unicast.test",
                multicast=["a2a.agent.group.grp-abc"],
                broadcast="",
            )

    def test_empty_multicast_list_accepted(self):
        ta = TopicAssignment(
            unicast="a2a.agent.unicast.test",
            multicast=[],
            broadcast="a2a.agent.broadcast.all",
        )
        assert ta.multicast == []
