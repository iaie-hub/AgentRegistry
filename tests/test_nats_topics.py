#!/usr/bin/env python3
"""Integration tests: send test messages to all Registry topics via live NATS.

Reads NATS connection and topic configuration from config/registry.yaml.

Usage:
    # Ensure NATS server and Agent Registry are running, then:
    PYTHONPATH=src python tests/test_nats_topics.py

    # Or run a single topic test:
    PYTHONPATH=src python tests/test_nats_topics.py register

Each test connects to NATS, publishes a properly formatted RegistryEnvelope
to the target topic using request-reply, and prints the response.

register test:
    Registers the agent, subscribes to all assigned topics (unicast/multicast/
    broadcast), and sends a heartbeat every 60 seconds until interrupted.
    All received messages are printed to stdout.
"""

import asyncio
import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
import time

import nats

logger = logging.getLogger("test_nats_topics")

# ---------------------------------------------------------------------------
# Load configuration from registry.yaml
# ---------------------------------------------------------------------------
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "registry.yaml"


def load_test_config() -> dict:
    """Load NATS and topic configuration from config/registry.yaml."""
    import os
    import re

    import yaml

    raw = CONFIG_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)

    # Substitute ${VAR_NAME} environment variable references
    env_pattern = re.compile(r"\$\{([^}]+)\}")

    def substitute(value):
        if isinstance(value, str):
            return env_pattern.sub(lambda m: os.environ.get(m.group(1), ""), value)
        elif isinstance(value, dict):
            return {k: substitute(v) for k, v in value.items()}
        elif isinstance(value, list):
            return [substitute(item) for item in value]
        return value

    return substitute(data)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)

_CONFIG = load_test_config()

# Extract NATS connection params
_MQ = _CONFIG.get("mq", {})
NATS_URL = _MQ.get("url", "nats://127.0.0.1:4222")
_CREDS = _MQ.get("credentials", {})
NATS_TOKEN = _CREDS.get("token")
NATS_USER = _CREDS.get("user")
NATS_PASS = _CREDS.get("password")

# Extract topic names (with defaults)
_TOPICS_CFG = _CONFIG.get("registry", {}).get("topics", {})
TOPICS = {
    "register": _TOPICS_CFG.get("agent_register", "registry.agent.register"),
    "heartbeat": _TOPICS_CFG.get("agent_heartbeat", "registry.agent.heartbeat"),
    "deregister": _TOPICS_CFG.get("agent_deregister", "registry.agent.deregister"),
    "discover": _TOPICS_CFG.get("agent_discover", "registry.agent.discover"),
    "discussion_create": _TOPICS_CFG.get("discussion_create", "registry.discussion.create"),
    "discussion_close": _TOPICS_CFG.get("discussion_close", "registry.discussion.close"),
    "discussion_list": _TOPICS_CFG.get("discussion_list", "registry.discussion.list"),
    "discussion_get": _TOPICS_CFG.get("discussion_get", "registry.discussion.get"),
    "cotask_create": _TOPICS_CFG.get("cotask_create", "registry.cotask.create"),
    "cotask_close": _TOPICS_CFG.get("cotask_close", "registry.cotask.close"),
    "cotask_list": _TOPICS_CFG.get("cotask_list", "registry.cotask.list"),
    "cotask_get": _TOPICS_CFG.get("cotask_get", "registry.cotask.get"),
}

REQUEST_TIMEOUT = 5.0  # seconds


# ---------------------------------------------------------------------------
# Helper: build a RegistryEnvelope JSON
# ---------------------------------------------------------------------------
def make_envelope(source: str, action: str, resource_type: str, payload: dict,
                   reply_to: str | None = None) -> bytes:
    """Build a RegistryEnvelope-compatible JSON message."""
    envelope = {
        "message_id": str(uuid.uuid4()),
        "timestamp": int(time.time() * 1000),
        "source": source,
        "seq": 1,
        "action": action,
        "resource_type": resource_type,
        "payload": payload,
    }
    if reply_to:
        envelope["reply_to"] = reply_to
    return json.dumps(envelope, ensure_ascii=False, default=str).encode("utf-8")


def print_result(topic_name: str, response_data: bytes | None):
    """Pretty-print a test result."""
    print(f"\n{'='*60}")
    print(f"  Topic: {topic_name}")
    print(f"{'='*60}")
    if response_data is None:
        print("  [No reply received (fire-and-forget)]")
    else:
        try:
            parsed = json.loads(response_data)
            print(json.dumps(parsed, indent=2, ensure_ascii=False))
        except Exception:
            print(f"  Raw: {response_data.decode('utf-8', errors='replace')}")
    print()


# ---------------------------------------------------------------------------
# NATS connection helper
# ---------------------------------------------------------------------------
async def connect_nats() -> nats.aio.client.Client:
    """Connect to NATS using configuration from registry.yaml."""
    options: dict = {"servers": NATS_URL}
    if NATS_TOKEN:
        options["token"] = NATS_TOKEN
    if NATS_USER and NATS_PASS:
        options["user"] = NATS_USER
        options["password"] = NATS_PASS
    return await nats.connect(**options)


# ---------------------------------------------------------------------------
# Test Payloads
# ---------------------------------------------------------------------------
TEST_AGENT_ID = "test-agent-fixed-001"


def get_agent_payload(agent_id: str) -> dict:
    """Generate an Agent Card payload for the given agent_id."""
    return {
        "agent_id": agent_id,
        "name": "Test IaaS Agent",
        "description": "A test agent for integration testing",
        "version": "1.0.0",
        "url": f"https://agent.example.com/{agent_id}",
        "mac": "AA:BB:CC:DD:EE:FF",
        "transport": "mq",
        "status": "online",
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "longRunningOperations": False,
            "stateTransitionHistory": False,
        },
        "skills": [
            {
                "id": "vm-management",
                "name": "VM Management",
                "description": "Create and manage virtual machines",
                "tags": ["vm", "iaas", "compute"],
                "examples": ["Create a new VM", "List running VMs"],
                "inputModes": ["text/plain"],
                "outputModes": ["text/plain"],
            },
            {
                "id": "network-config",
                "name": "Network Configuration",
                "description": "Configure network resources",
                "tags": ["network", "iaas"],
                "examples": ["Create a VPC"],
                "inputModes": ["text/plain"],
                "outputModes": ["text/plain"],
            },
        ],
    }



# ---------------------------------------------------------------------------
# Request helper — uses envelope.reply_to for application-level request-reply.
#
# Because the Registry uses JetStream durable consumers, msg.reply is the
# JetStream ACK address. Instead, we:
#   1. Generate a unique reply subject (like _INBOX.*)
#   2. Subscribe to it via core NATS
#   3. Set reply_to in the RegistryEnvelope
#   4. Publish the message (lands in JetStream stream)
#   5. Wait for the Registry handler to reply to our subject
# ---------------------------------------------------------------------------
async def send_and_wait_reply(nc: nats.aio.client.Client, subject: str,
                              source: str, action: str, resource_type: str,
                              payload: dict, timeout: float = REQUEST_TIMEOUT,
                              ) -> bytes | None:
    """Publish a message and wait for a reply via envelope.reply_to."""
    reply_subject = f"_TEST_INBOX.{uuid.uuid4().hex}"
    result: asyncio.Future[bytes] = asyncio.get_event_loop().create_future()

    async def on_reply(msg):
        if not result.done():
            result.set_result(msg.data)

    sub = await nc.subscribe(reply_subject, cb=on_reply)

    data = make_envelope(source, action, resource_type, payload, reply_to=reply_subject)
    await nc.publish(subject, data)

    try:
        return await asyncio.wait_for(result, timeout=timeout)
    except asyncio.TimeoutError:
        return None
    finally:
        await sub.unsubscribe()


async def send_fire_and_forget(nc: nats.aio.client.Client, subject: str,
                                source: str, action: str, resource_type: str,
                                payload: dict) -> None:
    """Publish a message without waiting for a reply."""
    data = make_envelope(source, action, resource_type, payload)
    await nc.publish(subject, data)


# ---------------------------------------------------------------------------
# Individual topic test functions
# ---------------------------------------------------------------------------
async def _send_heartbeat(nc: nats.aio.client.Client, agent_id: str) -> None:
    """Send a single heartbeat (fire-and-forget)."""
    await send_fire_and_forget(
        nc, TOPICS["heartbeat"],
        source=agent_id, action="heartbeat",
        resource_type="agent",
        payload={
            "agent_id": agent_id,
            "status": "online",
            "load": {
                "cpu": 35.2,
                "memory": 1024.0,
                "active_task_count": 3,
            },
        },
    )
    logger.info(f"[heartbeat] sent for {agent_id} (fire-and-forget)")


async def _heartbeat_loop(nc: nats.aio.client.Client, agent_id: str) -> None:
    """Send a heartbeat every 60 seconds until cancelled."""
    while True:
        await _send_heartbeat(nc, agent_id)
        await asyncio.sleep(60)


def _make_topic_message_handler(topic: str):
    """Return an async NATS message handler that pretty-prints received messages."""
    async def handler(msg):
        print(f"\n{'='*60}")
        print(f"  [RECEIVED] topic: {topic}")
        print(f"{'='*60}")
        try:
            parsed = json.loads(msg.data)
            print(json.dumps(parsed, indent=2, ensure_ascii=False))
        except Exception:
            print(f"  Raw: {msg.data.decode('utf-8', errors='replace')}")
        print()
    return handler


async def test_register(nc: nats.aio.client.Client) -> str | None:
    """Test: registry.agent.register — register a new agent.

    After a successful registration:
    - Subscribes to all topics returned by the Registry (unicast, multicast,
      broadcast) and prints every received message.
    - Sends a heartbeat immediately and then every 60 seconds.
    - Runs until interrupted with Ctrl+C (when invoked as a standalone test).

    Uses the fixed TEST_AGENT_ID for consistent cross-run identification.
    """
    payload = get_agent_payload(TEST_AGENT_ID)

    resp = await send_and_wait_reply(
        nc, TOPICS["register"],
        source=TEST_AGENT_ID, action="register",
        resource_type="agent", payload=payload,
    )
    print_result(TOPICS["register"], resp)

    if resp is None:
        return TEST_AGENT_ID

    # Parse assigned topics from the registration response
    try:
        parsed = json.loads(resp)
        assigned_topics: dict = (
            parsed.get("payload", {}).get("topics")
            or parsed.get("topics")
            or {}
        )
    except Exception:
        assigned_topics = {}

    if assigned_topics:
        # Subscribe to unicast
        unicast = assigned_topics.get("unicast")
        if unicast:
            await nc.subscribe(unicast, cb=_make_topic_message_handler(unicast))
            logger.info(f"[register] subscribed to UNICAST: {unicast}")

        # Subscribe to multicast groups
        multicasts = assigned_topics.get("multicast", [])
        if isinstance(multicasts, str):
            multicasts = [multicasts]
        for topic in multicasts:
            await nc.subscribe(topic, cb=_make_topic_message_handler(topic))
            logger.info(f"[register] subscribed to MULTICAST: {topic}")

        # Subscribe to broadcast
        broadcast = assigned_topics.get("broadcast")
        if broadcast:
            await nc.subscribe(broadcast, cb=_make_topic_message_handler(broadcast))
            logger.info(f"[register] subscribed to BROADCAST: {broadcast}")
    else:
        logger.info("[register] no topics returned by Registry — skipping subscriptions")

    # Send first heartbeat immediately, then schedule periodic ones
    await _send_heartbeat(nc, TEST_AGENT_ID)
    heartbeat_task = asyncio.create_task(_heartbeat_loop(nc, TEST_AGENT_ID))

    # When run as a standalone test, keep alive until Ctrl+C
    if len(sys.argv) > 1 and sys.argv[1] == "register":
        logger.info("\n🚀 Agent registered and listening. Press Ctrl+C to exit.\n")
        try:
            while True:
                await asyncio.sleep(1)
        except (asyncio.CancelledError, KeyboardInterrupt):
            pass
        finally:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
    else:
        # In full-suite mode: let the heartbeat task run in the background;
        # the caller (run_all) is responsible for draining/closing.
        # Store the task so run_all can cancel it at the end.
        test_register._heartbeat_task = heartbeat_task  # type: ignore[attr-defined]

    return TEST_AGENT_ID


async def test_discover(nc: nats.aio.client.Client) -> None:
    """Test: registry.agent.discover — discover agents by skills."""
    resp = await send_and_wait_reply(
        nc, TOPICS["discover"],
        source="test-client", action="discover",
        resource_type="agent",
        payload={"filter_skills": ["vm"]},
    )
    print_result(TOPICS["discover"], resp)


async def test_discussion_create(nc: nats.aio.client.Client) -> str | None:
    """Test: registry.discussion.create — create a discussion session.

    On success, the Registry broadcasts a discussion.created notification to
    a2a.agent.broadcast.all (per doc/agent/collaboration.md §1.5).
    The test subscribes to the broadcast topic before sending the request
    so it can capture and display the Registry-emitted broadcast.
    """
    # Subscribe to broadcast to capture the Registry notification
    broadcast_topic = "a2a.agent.broadcast.all"
    broadcast_msgs: list[bytes] = []

    async def _on_broadcast(msg):
        broadcast_msgs.append(msg.data)

    broadcast_sub = await nc.subscribe(broadcast_topic, cb=_on_broadcast)

    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_create"],
        source=TEST_AGENT_ID, action="discussion_create",
        resource_type="collaboration",
        payload={
            "topic_name": "Integration Test Discussion",
            "description": "A discussion created during integration testing",
            "tags": ["test", "integration"],
        },
    )
    print_result(TOPICS["discussion_create"], resp)

    # Give Registry a moment to publish the broadcast
    await asyncio.sleep(0.5)
    await broadcast_sub.unsubscribe()

    if broadcast_msgs:
        print(f"\n{'='*60}")
        print(f"  [BROADCAST] {broadcast_topic}")
        print(f"{'='*60}")
        for raw in broadcast_msgs:
            try:
                print(json.dumps(json.loads(raw), indent=2, ensure_ascii=False))
            except Exception:
                print(f"  Raw: {raw.decode('utf-8', errors='replace')}")
        print()

    if resp:
        try:
            parsed = json.loads(resp)
            return parsed.get("payload", {}).get("discussion_id")
        except Exception:
            pass
    return None


async def test_discussion_list(nc: nats.aio.client.Client) -> None:
    """Test: registry.discussion.list — list all active discussions."""
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_list"],
        source="test-client", action="discussion_list",
        resource_type="collaboration", payload={},
    )
    print_result(TOPICS["discussion_list"], resp)


async def test_discussion_get(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Test: registry.discussion.get — get a single discussion with participants."""
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_get"],
        source="test-client", action="discussion_get",
        resource_type="collaboration",
        payload={"discussion_id": discussion_id},
    )
    print_result(TOPICS["discussion_get"], resp)


async def test_discussion_close(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Test: registry.discussion.close — close an existing discussion."""
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_close"],
        source=TEST_AGENT_ID, action="discussion_close",
        resource_type="collaboration",
        payload={"discussion_id": discussion_id},
    )
    print_result(TOPICS["discussion_close"], resp)


async def test_cotask_create(nc: nats.aio.client.Client) -> str | None:
    """Test: registry.cotask.create — create a collaborative task.

    On success, the Registry broadcasts a cotask.created notification to
    a2a.agent.broadcast.all (per doc/agent/collaboration.md §2.5).
    The test subscribes to the broadcast topic before sending the request
    so it can capture and display the Registry-emitted broadcast.
    """
    # Subscribe to broadcast to capture the Registry notification
    broadcast_topic = "a2a.agent.broadcast.all"
    broadcast_msgs: list[bytes] = []

    async def _on_broadcast(msg):
        broadcast_msgs.append(msg.data)

    broadcast_sub = await nc.subscribe(broadcast_topic, cb=_on_broadcast)

    resp = await send_and_wait_reply(
        nc, TOPICS["cotask_create"],
        source=TEST_AGENT_ID, action="cotask_create",
        resource_type="collaboration",
        payload={
            "task_name": "Integration Test Cotask",
            "description": "A collaborative task created during integration testing",
            "required_skills": ["vm", "network"],
        },
    )
    print_result(TOPICS["cotask_create"], resp)

    # Give Registry a moment to publish the broadcast
    await asyncio.sleep(0.5)
    await broadcast_sub.unsubscribe()

    if broadcast_msgs:
        print(f"\n{'='*60}")
        print(f"  [BROADCAST] {broadcast_topic}")
        print(f"{'='*60}")
        for raw in broadcast_msgs:
            try:
                print(json.dumps(json.loads(raw), indent=2, ensure_ascii=False))
            except Exception:
                print(f"  Raw: {raw.decode('utf-8', errors='replace')}")
        print()

    if resp:
        try:
            parsed = json.loads(resp)
            return parsed.get("payload", {}).get("task_id")
        except Exception:
            pass
    return None


async def test_cotask_list(nc: nats.aio.client.Client) -> None:
    """Test: registry.cotask.list — list all active cotasks."""
    resp = await send_and_wait_reply(
        nc, TOPICS["cotask_list"],
        source="test-client", action="cotask_list",
        resource_type="collaboration", payload={},
    )
    print_result(TOPICS["cotask_list"], resp)


async def test_cotask_get(nc: nats.aio.client.Client, task_id: str) -> None:
    """Test: registry.cotask.get — get a single cotask with participants."""
    resp = await send_and_wait_reply(
        nc, TOPICS["cotask_get"],
        source="test-client", action="cotask_get",
        resource_type="collaboration",
        payload={"task_id": task_id},
    )
    print_result(TOPICS["cotask_get"], resp)


async def test_cotask_close(nc: nats.aio.client.Client, task_id: str) -> None:
    """Test: registry.cotask.close — close an existing cotask."""
    resp = await send_and_wait_reply(
        nc, TOPICS["cotask_close"],
        source=TEST_AGENT_ID, action="cotask_close",
        resource_type="collaboration",
        payload={"task_id": task_id},
    )
    print_result(TOPICS["cotask_close"], resp)


async def test_deregister(nc: nats.aio.client.Client) -> None:
    """Test: registry.agent.deregister — deregister the test agent."""
    resp = await send_and_wait_reply(
        nc, TOPICS["deregister"],
        source=TEST_AGENT_ID, action="deregister",
        resource_type="agent",
        payload={
            "agent_id": TEST_AGENT_ID,
            "reason": "integration test cleanup",
        },
    )
    print_result(TOPICS["deregister"], resp)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
SINGLE_TESTS = {
    "register": lambda nc: test_register(nc),
    "discover": lambda nc: test_discover(nc),
    "deregister": lambda nc: test_deregister(nc),
    "discussion_create": lambda nc: test_discussion_create(nc),
    "discussion_list": lambda nc: test_discussion_list(nc),
    "cotask_create": lambda nc: test_cotask_create(nc),
    "cotask_list": lambda nc: test_cotask_list(nc),
}


async def run_all(nc: nats.aio.client.Client) -> None:
    """Run the full test suite in logical order."""
    print("\n" + "🚀" * 20)
    print("  Agent Registry — NATS Topic Integration Tests")
    print(f"  Config: {CONFIG_PATH}")
    print(f"  NATS: {NATS_URL}")
    print(f"  Test Agent ID: {TEST_AGENT_ID}")
    print("🚀" * 20)

    # 1. Register agent (also subscribes to assigned topics and starts heartbeat)
    await test_register(nc)

    # 2. Discover agents
    await test_discover(nc)

    # 3. Discussion lifecycle
    discussion_id = await test_discussion_create(nc)
    await test_discussion_list(nc)
    if discussion_id:
        await test_discussion_get(nc, discussion_id)
        await test_discussion_close(nc, discussion_id)

    # 4. Cotask lifecycle
    task_id = await test_cotask_create(nc)
    await test_cotask_list(nc)
    if task_id:
        await test_cotask_get(nc, task_id)
        await test_cotask_close(nc, task_id)

    # 5. Deregister agent (cleanup)
    await test_deregister(nc)

    # Cancel background heartbeat task if still running
    heartbeat_task = getattr(test_register, "_heartbeat_task", None)
    if heartbeat_task and not heartbeat_task.done():
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass

    print("\n✅ All topic tests completed!")


async def run_single(nc: nats.aio.client.Client, test_name: str) -> None:
    """Run a single test by name."""
    if test_name in SINGLE_TESTS:
        await SINGLE_TESTS[test_name](nc)
    elif test_name == "discussion_get":
        disc_id = await test_discussion_create(nc)
        if disc_id:
            await test_discussion_get(nc, disc_id)
    elif test_name == "discussion_close":
        disc_id = await test_discussion_create(nc)
        if disc_id:
            await test_discussion_close(nc, disc_id)
    elif test_name == "cotask_get":
        tid = await test_cotask_create(nc)
        if tid:
            await test_cotask_get(nc, tid)
    elif test_name == "cotask_close":
        tid = await test_cotask_create(nc)
        if tid:
            await test_cotask_close(nc, tid)
    else:
        print(f"❌ Unknown test: '{test_name}'")
        available = list(SINGLE_TESTS.keys()) + [
            "discussion_get", "discussion_close", "cotask_get", "cotask_close"
        ]
        print(f"   Available: {', '.join(available)}")
        sys.exit(1)


async def main():
    print(f"Loading config from {CONFIG_PATH} ...")
    print(f"Connecting to NATS at {NATS_URL} ...")
    nc = await connect_nats()
    print("✅ Connected to NATS\n")

    try:
        if len(sys.argv) > 1:
            await run_single(nc, sys.argv[1])
        else:
            await run_all(nc)
    finally:
        await nc.drain()


if __name__ == "__main__":
    asyncio.run(main())
