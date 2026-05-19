#!/usr/bin/env python3
"""Integration tests: send test messages to all Registry topics via live NATS.

Reads NATS connection and topic configuration from config/registry.yaml.

Usage:
    # Run full test suite:
    PYTHONPATH=src python tests/test_nats_topics.py

    # Run a single test (some accept --target for IDs):
    PYTHONPATH=src python tests/test_nats_topics.py register
    PYTHONPATH=src python tests/test_nats_topics.py discussion_create
    PYTHONPATH=src python tests/test_nats_topics.py discussion_join    --target disc-a1b2c3d4
    PYTHONPATH=src python tests/test_nats_topics.py discussion_send    --target disc-a1b2c3d4 --message "Hello"
    PYTHONPATH=src python tests/test_nats_topics.py discussion_close   --target disc-a1b2c3d4
    PYTHONPATH=src python tests/test_nats_topics.py cowork_create
    PYTHONPATH=src python tests/test_nats_topics.py cowork_join        --target task-e5f6a7b8
    PYTHONPATH=src python tests/test_nats_topics.py cowork_send        --target task-e5f6a7b8 --message "Hello"
    PYTHONPATH=src python tests/test_nats_topics.py cowork_close       --target task-e5f6a7b8

Behaviour notes:
  - discussion_create / cowork_create: after creation, auto-joins the group,
    subscribes to its topic, and listens for messages until Ctrl+C, then
    closes the group/task and deregisters the agent.
  - discussion_join / cowork_join: joins an existing group/task by ID and
    listens for messages until Ctrl+C.
  - discussion_send / cowork_send: sends a single test message to the group/task.
  - discussion_close / cowork_close: closes the group/task specified by --target.
    If --target is omitted, creates one first then closes it.
  - register: registers the agent, listens on all assigned topics, sends
    heartbeats every 60 s, and deregisters cleanly on Ctrl+C.
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import uuid
import time
from pathlib import Path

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

_MQ = _CONFIG.get("mq", {})
NATS_URL = os.environ.get("AGENT_REGISTRY_NATS_URL") or _MQ.get("url") or "nats://127.0.0.1:4222"
_CREDS = _MQ.get("credentials", {})
NATS_TOKEN = os.environ.get("AGENT_REGISTRY_NATS_TOKEN") or _CREDS.get("token")
NATS_USER = _CREDS.get("user")
NATS_PASS = _CREDS.get("password")

_TOPICS_CFG = _CONFIG.get("registry", {}).get("topics", {})
TOPICS = {
    "register":         _TOPICS_CFG.get("agent_register",    "registry.agent.register"),
    "heartbeat":        _TOPICS_CFG.get("agent_heartbeat",   "registry.agent.heartbeat"),
    "deregister":       _TOPICS_CFG.get("agent_deregister",  "registry.agent.deregister"),
    "discover":         _TOPICS_CFG.get("agent_discover",    "registry.agent.discover"),
    "discussion_create": _TOPICS_CFG.get("discussion_create", "registry.discussion.create"),
    "discussion_close":  _TOPICS_CFG.get("discussion_close",  "registry.discussion.close"),
    "discussion_list":   _TOPICS_CFG.get("discussion_list",   "registry.discussion.list"),
    "discussion_get":    _TOPICS_CFG.get("discussion_get",    "registry.discussion.get"),
    "cowork_create":    _TOPICS_CFG.get("cowork_create",     "registry.cowork.create"),
    "cowork_close":     _TOPICS_CFG.get("cowork_close",      "registry.cowork.close"),
    "cowork_list":      _TOPICS_CFG.get("cowork_list",       "registry.cowork.list"),
    "cowork_get":       _TOPICS_CFG.get("cowork_get",        "registry.cowork.get"),
}

REQUEST_TIMEOUT = 5.0  # seconds

TEST_AGENT_ID = f"test-agent-{uuid.uuid4().hex[:8]}"


# ---------------------------------------------------------------------------
# Low-level helpers
# ---------------------------------------------------------------------------

def make_envelope(
    source: str,
    action: str,
    resource_type: str,
    payload: dict,
    reply_to: str | None = None,
) -> bytes:
    """Build a RegistryEnvelope-compatible JSON message."""
    envelope = {
        "message_id": str(uuid.uuid4()),
        "request_id": str(uuid.uuid4()),
        "message_type": "req",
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


def print_result(label: str, response_data: bytes | None) -> None:
    """Pretty-print a request/response pair."""
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"{'='*60}")
    if response_data is None:
        print("  [No reply received — timeout or fire-and-forget]")
    else:
        try:
            print(json.dumps(json.loads(response_data), indent=2, ensure_ascii=False))
        except Exception:
            print(f"  Raw: {response_data.decode('utf-8', errors='replace')}")
    print()


def print_received(topic: str, data: bytes) -> None:
    """Pretty-print an inbound message."""
    print(f"\n{'─'*60}")
    print(f"  [RECEIVED] {topic}")
    print(f"{'─'*60}")
    try:
        print(json.dumps(json.loads(data), indent=2, ensure_ascii=False))
    except Exception:
        print(f"  Raw: {data.decode('utf-8', errors='replace')}")
    print()


async def connect_nats() -> nats.aio.client.Client:
    """Connect to NATS using configuration from registry.yaml."""
    options: dict = {"servers": NATS_URL}
    if NATS_TOKEN:
        options["token"] = NATS_TOKEN
    if NATS_USER and NATS_PASS:
        options["user"] = NATS_USER
        options["password"] = NATS_PASS
    return await nats.connect(**options)


async def send_and_wait_reply(
    nc: nats.aio.client.Client,
    subject: str,
    source: str,
    action: str,
    resource_type: str,
    payload: dict,
    timeout: float = REQUEST_TIMEOUT,
) -> bytes | None:
    """Publish a RegistryEnvelope and wait for the application-level reply.

    The Registry uses JetStream durable consumers, so msg.reply is the
    JetStream ACK address — not the application reply address.  We embed
    a temporary _TEST_INBOX subject in envelope.reply_to instead.
    """
    reply_subject = f"_TEST_INBOX.{uuid.uuid4().hex}"
    loop = asyncio.get_event_loop()
    result: asyncio.Future[bytes] = loop.create_future()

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


async def send_fire_and_forget(
    nc: nats.aio.client.Client,
    subject: str,
    source: str,
    action: str,
    resource_type: str,
    payload: dict,
) -> None:
    """Publish a message without waiting for a reply."""
    data = make_envelope(source, action, resource_type, payload)
    await nc.publish(subject, data)


# ---------------------------------------------------------------------------
# Agent payload
# ---------------------------------------------------------------------------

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
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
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
# Heartbeat helpers
# ---------------------------------------------------------------------------

async def _send_heartbeat(nc: nats.aio.client.Client, agent_id: str) -> None:
    await send_fire_and_forget(
        nc, TOPICS["heartbeat"],
        source=agent_id, action="heartbeat", resource_type="agent",
        payload={
            "agent_id": agent_id,
            "status": "online",
            "load": {"cpu": 35.2, "memory": 1024.0, "active_task_count": 3},
        },
    )
    logger.info(f"[heartbeat] sent for {agent_id}")


async def _heartbeat_loop(nc: nats.aio.client.Client, agent_id: str) -> None:
    """Send a heartbeat every 60 seconds until cancelled."""
    while True:
        await _send_heartbeat(nc, agent_id)
        await asyncio.sleep(60)


# ---------------------------------------------------------------------------
# Agent register / deregister
# ---------------------------------------------------------------------------

async def _do_register(nc: nats.aio.client.Client) -> dict:
    """Register TEST_AGENT_ID and return the assigned topics dict (may be empty)."""
    resp = await send_and_wait_reply(
        nc, TOPICS["register"],
        source=TEST_AGENT_ID, action="register", resource_type="agent",
        payload=get_agent_payload(TEST_AGENT_ID),
    )
    print_result(f"register → {TOPICS['register']}", resp)
    if resp is None:
        return {}
    try:
        parsed = json.loads(resp)
        return (
            parsed.get("payload", {}).get("topics")
            or parsed.get("topics")
            or {}
        )
    except Exception:
        return {}


async def _do_deregister(nc: nats.aio.client.Client) -> None:
    """Deregister TEST_AGENT_ID."""
    resp = await send_and_wait_reply(
        nc, TOPICS["deregister"],
        source=TEST_AGENT_ID, action="deregister", resource_type="agent",
        payload={"agent_id": TEST_AGENT_ID, "reason": "integration test cleanup"},
    )
    print_result(f"deregister → {TOPICS['deregister']}", resp)


async def test_register(nc: nats.aio.client.Client, is_standalone: bool = False) -> str | None:
    """Register agent, subscribe to assigned topics, heartbeat every 60 s.

    Standalone mode: keeps running until Ctrl+C, then deregisters cleanly.
    Suite mode: starts heartbeat in background; caller must cancel it.
    """
    assigned_topics = await _do_register(nc)

    def _make_handler(topic: str):
        async def handler(msg):
            try:
                envelope = json.loads(msg.data.decode("utf-8"))
                if envelope.get("source") == TEST_AGENT_ID:
                    return
            except Exception:
                pass
            print_received(topic, msg.data)
        return handler

    if assigned_topics:
        unicast = assigned_topics.get("unicast")
        if unicast:
            await nc.subscribe(unicast, cb=_make_handler(unicast))
            logger.info(f"[register] subscribed UNICAST: {unicast}")

        multicasts = assigned_topics.get("multicast", [])
        if isinstance(multicasts, str):
            multicasts = [multicasts]
        for t in multicasts:
            await nc.subscribe(t, cb=_make_handler(t))
            logger.info(f"[register] subscribed MULTICAST: {t}")

        broadcast = assigned_topics.get("broadcast")
        if broadcast:
            await nc.subscribe(broadcast, cb=_make_handler(broadcast))
            logger.info(f"[register] subscribed BROADCAST: {broadcast}")
    else:
        logger.info("[register] no topics returned — skipping subscriptions")

    await _send_heartbeat(nc, TEST_AGENT_ID)
    heartbeat_task = asyncio.create_task(_heartbeat_loop(nc, TEST_AGENT_ID))

    if is_standalone:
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
            await _do_deregister(nc)
    else:
        test_register._heartbeat_task = heartbeat_task  # type: ignore[attr-defined]

    return TEST_AGENT_ID


async def test_discover(nc: nats.aio.client.Client) -> None:
    resp = await send_and_wait_reply(
        nc, TOPICS["discover"],
        source=TEST_AGENT_ID, action="discover", resource_type="agent",
        payload={"filter_skills": ["vm"]},
    )
    print_result(f"discover → {TOPICS['discover']}", resp)


# ---------------------------------------------------------------------------
# Discussion helpers
# ---------------------------------------------------------------------------

async def _join_discussion(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Publish a join message to the discussion topic (fire-and-forget)."""
    disc_topic = f"a2a.discussion.{discussion_id}"
    await send_fire_and_forget(
        nc, disc_topic,
        source=TEST_AGENT_ID, action="join", resource_type="discussion",
        payload={"action": "join", "agent_id": TEST_AGENT_ID, "message": "加入讨论"},
    )
    logger.info(f"[discussion] joined {disc_topic}")


async def _close_discussion(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Close a discussion group via Registry."""
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_close"],
        source=TEST_AGENT_ID, action="discussion_close", resource_type="collaboration",
        payload={"discussion_id": discussion_id},
    )
    print_result(f"discussion_close → {TOPICS['discussion_close']} (id={discussion_id})", resp)


async def _listen_discussion(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Subscribe to discussion topic and block until Ctrl+C."""
    disc_topic = f"a2a.discussion.{discussion_id}"

    async def handler(msg):
        try:
            envelope = json.loads(msg.data.decode("utf-8"))
            if envelope.get("source") == TEST_AGENT_ID:
                return
        except Exception:
            pass
        print_received(disc_topic, msg.data)

    sub = await nc.subscribe(disc_topic, cb=handler)
    logger.info(f"[discussion] listening on {disc_topic} — press Ctrl+C to exit")
    try:
        while True:
            await asyncio.sleep(1)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        await sub.unsubscribe()


# ---------------------------------------------------------------------------
# Discussion tests
# ---------------------------------------------------------------------------

async def test_discussion_create(
    nc: nats.aio.client.Client,
    is_standalone: bool = False,
    topic_name: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> str | None:
    """Create a discussion, auto-join, listen for messages.

    Standalone: blocks until Ctrl+C, then closes the discussion.
    Suite mode: returns discussion_id immediately (no blocking).
    """
    broadcast_topic = "a2a.agent.broadcast.all"
    broadcast_msgs: list[bytes] = []

    async def _on_broadcast(msg):
        broadcast_msgs.append(msg.data)

    broadcast_sub = await nc.subscribe(broadcast_topic, cb=_on_broadcast)

    payload = {
        "topic_name": topic_name or "Integration Test Discussion",
        "description": description or "A discussion created during integration testing",
        "tags": tags if tags is not None else ["test", "integration"],
        "conversation": [
            {"role": "user",      "content": "我们需要讨论模型部署策略"},
            {"role": "assistant", "content": "好的，我来发起一个讨论组"},
        ],
    }

    if topic_name:
        payload["conversation"][0]["content"] = f"我们需要讨论：{topic_name}"

    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_create"],
        source=TEST_AGENT_ID, action="discussion_create", resource_type="collaboration",
        payload=payload,
    )
    print_result(f"discussion_create → {TOPICS['discussion_create']}", resp)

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

    disc_id: str | None = None
    if resp:
        try:
            p = json.loads(resp).get("payload", {})
            disc_id = p.get("discussion_id")
            if disc_id:
                logger.info(f"[discussion_create] id={disc_id}, topic={p.get('topic')}")
        except Exception:
            pass

    if not disc_id:
        return None

    if is_standalone:
        # Auto-join then listen; close on exit
        await _join_discussion(nc, disc_id)
        try:
            await _listen_discussion(nc, disc_id)
        finally:
            await _close_discussion(nc, disc_id)

    return disc_id


async def test_discussion_join(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Join an existing discussion and listen for messages until Ctrl+C."""
    await _join_discussion(nc, discussion_id)
    await _listen_discussion(nc, discussion_id)


async def test_discussion_send(
    nc: nats.aio.client.Client,
    discussion_id: str,
    message: str = "这是一条来自集成测试的消息",
) -> None:
    """Send a single test message to a discussion group."""
    disc_topic = f"a2a.discussion.{discussion_id}"
    await send_fire_and_forget(
        nc, disc_topic,
        source=TEST_AGENT_ID, action="message", resource_type="discussion",
        payload={
            "action": "message",
            "agent_id": TEST_AGENT_ID,
            "message": message,
        },
    )
    logger.info(f"[discussion_send] sent to {disc_topic}: {message!r}")


async def test_discussion_close(nc: nats.aio.client.Client, discussion_id: str) -> None:
    """Close the specified discussion group."""
    await _close_discussion(nc, discussion_id)


async def test_discussion_list(nc: nats.aio.client.Client) -> None:
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_list"],
        source=TEST_AGENT_ID, action="discussion_list", resource_type="collaboration",
        payload={},
    )
    print_result(f"discussion_list → {TOPICS['discussion_list']}", resp)


async def test_discussion_get(nc: nats.aio.client.Client, discussion_id: str) -> None:
    resp = await send_and_wait_reply(
        nc, TOPICS["discussion_get"],
        source=TEST_AGENT_ID, action="discussion_get", resource_type="collaboration",
        payload={"discussion_id": discussion_id},
    )
    print_result(f"discussion_get → {TOPICS['discussion_get']} (id={discussion_id})", resp)


# ---------------------------------------------------------------------------
# Cowork helpers
# ---------------------------------------------------------------------------

async def _join_cowork(nc: nats.aio.client.Client, task_id: str) -> None:
    """Publish a join message to the cowork topic (fire-and-forget)."""
    cowork_topic = f"a2a.cowork.{task_id}"
    await send_fire_and_forget(
        nc, cowork_topic,
        source=TEST_AGENT_ID, action="join", resource_type="cowork",
        payload={
            "action": "join",
            "agent_id": TEST_AGENT_ID,
            "offered_skills": ["vm", "network"],
        },
    )
    logger.info(f"[cowork] joined {cowork_topic}")


async def _close_cowork(nc: nats.aio.client.Client, task_id: str) -> None:
    """Close a cowork via Registry."""
    resp = await send_and_wait_reply(
        nc, TOPICS["cowork_close"],
        source=TEST_AGENT_ID, action="cowork_close", resource_type="collaboration",
        payload={"task_id": task_id},
    )
    print_result(f"cowork_close → {TOPICS['cowork_close']} (id={task_id})", resp)


async def _listen_cowork(nc: nats.aio.client.Client, task_id: str) -> None:
    """Subscribe to cowork topic and block until Ctrl+C."""
    cowork_topic = f"a2a.cowork.{task_id}"

    async def handler(msg):
        try:
            envelope = json.loads(msg.data.decode("utf-8"))
            if envelope.get("source") == TEST_AGENT_ID:
                return
        except Exception:
            pass
        print_received(cowork_topic, msg.data)

    sub = await nc.subscribe(cowork_topic, cb=handler)
    logger.info(f"[cowork] listening on {cowork_topic} — press Ctrl+C to exit")
    try:
        while True:
            await asyncio.sleep(1)
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        await sub.unsubscribe()


# ---------------------------------------------------------------------------
# Cowork tests
# ---------------------------------------------------------------------------

async def test_cowork_create(
    nc: nats.aio.client.Client,
    is_standalone: bool = False,
    task_name: str | None = None,
    description: str | None = None,
    required_skills: list[str] | None = None,
    priority: str | None = None,
) -> str | None:
    """Create a cowork, auto-join, listen for messages.

    Standalone: blocks until Ctrl+C, then closes the cowork.
    Suite mode: returns task_id immediately (no blocking).
    """
    broadcast_topic = "a2a.agent.broadcast.all"
    broadcast_msgs: list[bytes] = []

    async def _on_broadcast(msg):
        broadcast_msgs.append(msg.data)

    broadcast_sub = await nc.subscribe(broadcast_topic, cb=_on_broadcast)

    payload = {
        "task_name": task_name or "Integration Test Cowork",
        "description": description or "A collaborative task created during integration testing",
        "required_skills": required_skills if required_skills is not None else ["vm", "network"],
        "priority": priority or "normal",
        "conversation": [
            {"role": "user",      "content": "需要协作完成全栈部署任务"},
            {"role": "assistant", "content": "好的，我来创建一个协作任务"},
        ],
    }

    if task_name:
        payload["conversation"][0]["content"] = f"需要协作完成：{task_name}"

    resp = await send_and_wait_reply(
        nc, TOPICS["cowork_create"],
        source=TEST_AGENT_ID, action="cowork_create", resource_type="collaboration",
        payload=payload,
    )
    print_result(f"cowork_create → {TOPICS['cowork_create']}", resp)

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

    task_id: str | None = None
    if resp:
        try:
            p = json.loads(resp).get("payload", {})
            task_id = p.get("task_id")
            if task_id:
                logger.info(f"[cowork_create] id={task_id}, topic={p.get('topic')}")
        except Exception:
            pass

    if not task_id:
        return None

    if is_standalone:
        # Auto-join then listen; close on exit
        await _join_cowork(nc, task_id)
        try:
            await _listen_cowork(nc, task_id)
        finally:
            await _close_cowork(nc, task_id)

    return task_id


async def test_cowork_join(nc: nats.aio.client.Client, task_id: str) -> None:
    """Join an existing cowork and listen for messages until Ctrl+C."""
    await _join_cowork(nc, task_id)
    await _listen_cowork(nc, task_id)


async def test_cowork_send(
    nc: nats.aio.client.Client,
    task_id: str,
    message: str = "这是一条来自集成测试的协作消息",
) -> None:
    """Send a single test message to a cowork group."""
    cowork_topic = f"a2a.cowork.{task_id}"
    await send_fire_and_forget(
        nc, cowork_topic,
        source=TEST_AGENT_ID, action="message", resource_type="cowork",
        payload={
            "action": "message",
            "agent_id": TEST_AGENT_ID,
            "message": message,
        },
    )
    logger.info(f"[cowork_send] sent to {cowork_topic}: {message!r}")


async def test_cowork_close(nc: nats.aio.client.Client, task_id: str) -> None:
    """Close the specified cowork."""
    await _close_cowork(nc, task_id)


async def test_cowork_list(nc: nats.aio.client.Client) -> None:
    resp = await send_and_wait_reply(
        nc, TOPICS["cowork_list"],
        source=TEST_AGENT_ID, action="cowork_list", resource_type="collaboration",
        payload={},
    )
    print_result(f"cowork_list → {TOPICS['cowork_list']}", resp)


async def test_cowork_get(nc: nats.aio.client.Client, task_id: str) -> None:
    resp = await send_and_wait_reply(
        nc, TOPICS["cowork_get"],
        source=TEST_AGENT_ID, action="cowork_get", resource_type="collaboration",
        payload={"task_id": task_id},
    )
    print_result(f"cowork_get → {TOPICS['cowork_get']} (id={task_id})", resp)


# ---------------------------------------------------------------------------
# Full test suite
# ---------------------------------------------------------------------------

async def run_all(nc: nats.aio.client.Client) -> None:
    """Run the full test suite in logical order."""
    print("\n" + "🚀" * 20)
    print("  Agent Registry — NATS Topic Integration Tests")
    print(f"  Config:   {CONFIG_PATH}")
    print(f"  NATS:     {NATS_URL}")
    print(f"  Agent ID: {TEST_AGENT_ID}")
    print("🚀" * 20)

    # 1. Register
    await test_register(nc, is_standalone=False)

    # 2. Discover
    await test_discover(nc)

    # 3. Discussion lifecycle
    disc_id = await test_discussion_create(nc, is_standalone=False)
    await test_discussion_list(nc)
    if disc_id:
        await test_discussion_get(nc, disc_id)
        await test_discussion_send(nc, disc_id, "全套测试消息 — 讨论组")
        await test_discussion_close(nc, disc_id)

    # 4. Cowork lifecycle
    task_id = await test_cowork_create(nc, is_standalone=False)
    await test_cowork_list(nc)
    if task_id:
        await test_cowork_get(nc, task_id)
        await test_cowork_send(nc, task_id, "全套测试消息 — 协作任务")
        await test_cowork_close(nc, task_id)

    # 5. Deregister
    await _do_deregister(nc)

    # Cancel background heartbeat
    heartbeat_task = getattr(test_register, "_heartbeat_task", None)
    if heartbeat_task and not heartbeat_task.done():
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass

    print("\n✅ All topic tests completed!")


# ---------------------------------------------------------------------------
# Single-test dispatcher
# ---------------------------------------------------------------------------

async def run_single(
    nc: nats.aio.client.Client,
    test_name: str,
    args: argparse.Namespace,
) -> None:
    """Dispatch a single named test."""
    target = args.target
    message = args.message

    # ── register ──────────────────────────────────────────────────────────
    if test_name == "register":
        await test_register(nc, is_standalone=True)

    # ── discover ──────────────────────────────────────────────────────────
    elif test_name == "discover":
        await test_discover(nc)

    # ── deregister ────────────────────────────────────────────────────────
    elif test_name == "deregister":
        await _do_deregister(nc)

    # ── discussion_create ─────────────────────────────────────────────────
    elif test_name == "discussion_create":
        topic_name = args.topic_name or message
        description = args.description
        tags = [t.strip() for t in args.tags.split(",")] if args.tags else None
        await test_register(nc, is_standalone=False)
        try:
            await test_discussion_create(
                nc,
                is_standalone=True,
                topic_name=topic_name,
                description=description,
                tags=tags,
            )
        finally:
            await _do_deregister(nc)
            heartbeat_task = getattr(test_register, "_heartbeat_task", None)
            if heartbeat_task and not heartbeat_task.done():
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

    # ── discussion_join ───────────────────────────────────────────────────
    elif test_name == "discussion_join":
        if not target:
            print("❌  --target <discussion_id> is required for discussion_join")
            sys.exit(1)
        await test_discussion_join(nc, target)

    # ── discussion_send ───────────────────────────────────────────────────
    elif test_name == "discussion_send":
        if not target:
            print("❌  --target <discussion_id> is required for discussion_send")
            sys.exit(1)
        await test_discussion_send(nc, target, message or "这是一条来自集成测试的消息")

    # ── discussion_close ──────────────────────────────────────────────────
    elif test_name == "discussion_close":
        if target:
            await test_discussion_close(nc, target)
        else:
            # No target: create one then close it
            topic_name = args.topic_name or message
            description = args.description
            tags = [t.strip() for t in args.tags.split(",")] if args.tags else None
            await test_register(nc, is_standalone=False)
            try:
                disc_id = await test_discussion_create(
                    nc,
                    is_standalone=False,
                    topic_name=topic_name,
                    description=description,
                    tags=tags,
                )
                if disc_id:
                    await test_discussion_close(nc, disc_id)
            finally:
                await _do_deregister(nc)
                heartbeat_task = getattr(test_register, "_heartbeat_task", None)
                if heartbeat_task and not heartbeat_task.done():
                    heartbeat_task.cancel()
                    try:
                        await heartbeat_task
                    except asyncio.CancelledError:
                        pass

    # ── discussion_list ───────────────────────────────────────────────────
    elif test_name == "discussion_list":
        await test_discussion_list(nc)

    # ── discussion_get ────────────────────────────────────────────────────
    elif test_name == "discussion_get":
        if target:
            await test_discussion_get(nc, target)
        else:
            topic_name = args.topic_name or message
            description = args.description
            tags = [t.strip() for t in args.tags.split(",")] if args.tags else None
            await test_register(nc, is_standalone=False)
            try:
                disc_id = await test_discussion_create(
                    nc,
                    is_standalone=False,
                    topic_name=topic_name,
                    description=description,
                    tags=tags,
                )
                if disc_id:
                    await test_discussion_get(nc, disc_id)
            finally:
                await _do_deregister(nc)
                heartbeat_task = getattr(test_register, "_heartbeat_task", None)
                if heartbeat_task and not heartbeat_task.done():
                    heartbeat_task.cancel()
                    try:
                        await heartbeat_task
                    except asyncio.CancelledError:
                        pass

    # ── cowork_create ─────────────────────────────────────────────────────
    elif test_name == "cowork_create":
        task_name = args.task_name or args.topic_name or message
        description = args.description
        required_skills = [s.strip() for s in args.skills.split(",")] if args.skills else None
        priority = args.priority
        await test_register(nc, is_standalone=False)
        try:
            await test_cowork_create(
                nc,
                is_standalone=True,
                task_name=task_name,
                description=description,
                required_skills=required_skills,
                priority=priority,
            )
        finally:
            await _do_deregister(nc)
            heartbeat_task = getattr(test_register, "_heartbeat_task", None)
            if heartbeat_task and not heartbeat_task.done():
                heartbeat_task.cancel()
                try:
                    await heartbeat_task
                except asyncio.CancelledError:
                    pass

    # ── cowork_join ───────────────────────────────────────────────────────
    elif test_name == "cowork_join":
        if not target:
            print("❌  --target <task_id> is required for cowork_join")
            sys.exit(1)
        await test_cowork_join(nc, target)

    # ── cowork_send ───────────────────────────────────────────────────────
    elif test_name == "cowork_send":
        if not target:
            print("❌  --target <task_id> is required for cowork_send")
            sys.exit(1)
        await test_cowork_send(nc, target, message or "这是一条来自集成测试的协作消息")

    # ── cowork_close ──────────────────────────────────────────────────────
    elif test_name == "cowork_close":
        if target:
            await test_cowork_close(nc, target)
        else:
            task_name = args.task_name or args.topic_name or message
            description = args.description
            required_skills = [s.strip() for s in args.skills.split(",")] if args.skills else None
            priority = args.priority
            await test_register(nc, is_standalone=False)
            try:
                task_id = await test_cowork_create(
                    nc,
                    is_standalone=False,
                    task_name=task_name,
                    description=description,
                    required_skills=required_skills,
                    priority=priority,
                )
                if task_id:
                    await test_cowork_close(nc, task_id)
            finally:
                await _do_deregister(nc)
                heartbeat_task = getattr(test_register, "_heartbeat_task", None)
                if heartbeat_task and not heartbeat_task.done():
                    heartbeat_task.cancel()
                    try:
                        await heartbeat_task
                    except asyncio.CancelledError:
                        pass

    # ── cowork_list ───────────────────────────────────────────────────────
    elif test_name == "cowork_list":
        await test_cowork_list(nc)

    # ── cowork_get ────────────────────────────────────────────────────────
    elif test_name == "cowork_get":
        if target:
            await test_cowork_get(nc, target)
        else:
            task_name = args.task_name or args.topic_name or message
            description = args.description
            required_skills = [s.strip() for s in args.skills.split(",")] if args.skills else None
            priority = args.priority
            await test_register(nc, is_standalone=False)
            try:
                task_id = await test_cowork_create(
                    nc,
                    is_standalone=False,
                    task_name=task_name,
                    description=description,
                    required_skills=required_skills,
                    priority=priority,
                )
                if task_id:
                    await test_cowork_get(nc, task_id)
            finally:
                await _do_deregister(nc)
                heartbeat_task = getattr(test_register, "_heartbeat_task", None)
                if heartbeat_task and not heartbeat_task.done():
                    heartbeat_task.cancel()
                    try:
                        await heartbeat_task
                    except asyncio.CancelledError:
                        pass

    else:
        available = [
            "register", "discover", "deregister",
            "discussion_create", "discussion_join", "discussion_send",
            "discussion_close", "discussion_list", "discussion_get",
            "cowork_create", "cowork_join", "cowork_send",
            "cowork_close", "cowork_list", "cowork_get",
        ]
        print(f"❌  Unknown test: '{test_name}'")
        print(f"   Available: {', '.join(available)}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Integration tests for Agent Registry NATS topics.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python tests/test_nats_topics.py                                   # full suite
  python tests/test_nats_topics.py register                          # register & listen
  python tests/test_nats_topics.py discussion_create                 # create, join, listen
  python tests/test_nats_topics.py discussion_join  --target disc-xx # join existing
  python tests/test_nats_topics.py discussion_send  --target disc-xx --message "Hi"
  python tests/test_nats_topics.py discussion_close --target disc-xx # close specific
  python tests/test_nats_topics.py cowork_create                     # create, join, listen
  python tests/test_nats_topics.py cowork_join      --target task-xx # join existing
  python tests/test_nats_topics.py cowork_send      --target task-xx --message "Hi"
  python tests/test_nats_topics.py cowork_close     --target task-xx # close specific
""",
    )
    parser.add_argument(
        "test_name",
        nargs="?",
        help="Name of the single test to run. Omit to run the full suite.",
    )
    parser.add_argument(
        "--id",
        help="Agent ID to use (default: auto-generated).",
    )
    parser.add_argument(
        "--target",
        help="discussion_id or task_id for join/send/close/get operations.",
    )
    parser.add_argument(
        "--message",
        help="Message text for discussion_send / cowork_send, or fallback topic/task name.",
    )
    parser.add_argument(
        "--topic-name",
        help="Topic name for discussion_create or task name for cowork_create.",
    )
    parser.add_argument(
        "--task-name",
        help="Task name for cowork_create.",
    )
    parser.add_argument(
        "--description",
        help="Description for discussion_create / cowork_create.",
    )
    parser.add_argument(
        "--tags",
        help="Comma-separated tags for discussion_create (e.g. 'tag1,tag2').",
    )
    parser.add_argument(
        "--skills",
        help="Comma-separated required skills for cowork_create (e.g. 'vm,network').",
    )
    parser.add_argument(
        "--priority",
        choices=["low", "normal", "high", "urgent"],
        default="normal",
        help="Priority for cowork_create (default: normal).",
    )
    return parser.parse_args()


async def main() -> None:
    args = parse_args()

    if args.id:
        global TEST_AGENT_ID
        TEST_AGENT_ID = args.id

    print(f"Loading config from {CONFIG_PATH} ...")
    print(f"Connecting to NATS at {NATS_URL} ...")
    nc = await connect_nats()
    print("✅ Connected to NATS\n")

    try:
        if args.test_name:
            await run_single(nc, args.test_name, args)
        else:
            await run_all(nc)
    finally:
        await nc.drain()


if __name__ == "__main__":
    asyncio.run(main())
