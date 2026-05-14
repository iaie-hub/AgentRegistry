#!/usr/bin/env python3
"""Mock Agent: registers with the Registry and listens to assigned topics.

Usage:
    PYTHONPATH=src python tests/mock_agent.py
"""

import asyncio
import json
import logging
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

import nats

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout
)
logger = logging.getLogger("MockAgent")

# ---------------------------------------------------------------------------
# Configuration Helpers (Reused from test_nats_topics.py)
# ---------------------------------------------------------------------------
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "registry.yaml"

def load_test_config() -> dict:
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

_CONFIG = load_test_config()
_MQ = _CONFIG.get("mq", {})
NATS_URL = _MQ.get("url", "nats://127.0.0.1:4222")
_CREDS = _MQ.get("credentials", {})
NATS_TOKEN = _CREDS.get("token")
NATS_USER = _CREDS.get("user")
NATS_PASS = _CREDS.get("password")

_TOPICS_CFG = _CONFIG.get("registry", {}).get("topics", {})
REG_TOPIC_REGISTER = _TOPICS_CFG.get("agent_register", "registry.agent.register")
REG_TOPIC_HEARTBEAT = _TOPICS_CFG.get("agent_heartbeat", "registry.agent.heartbeat")

# ---------------------------------------------------------------------------
# Mock Agent Class
# ---------------------------------------------------------------------------
class MockAgent:
    def __init__(self, agent_id: str | None = None):
        self.agent_id = agent_id or f"mock-agent-{uuid.uuid4().hex[:8]}"
        self.nc = nats.aio.client.Client()
        self.topics = {}
        self.is_running = False

    async def connect(self):
        options = {"servers": NATS_URL}
        if NATS_TOKEN:
            options["token"] = NATS_TOKEN
        if NATS_USER and NATS_PASS:
            options["user"] = NATS_USER
            options["password"] = NATS_PASS
        
        logger.info(f"Connecting to NATS at {NATS_URL}...")
        await self.nc.connect(**options)
        logger.info("✅ Connected to NATS")

    def _make_envelope(self, action: str, resource_type: str, payload: dict, reply_to: str | None = None) -> bytes:
        envelope = {
            "message_id": str(uuid.uuid4()),
            "timestamp": datetime.now(UTC).isoformat(),
            "source": self.agent_id,
            "action": action,
            "resource_type": resource_type,
            "payload": payload,
        }
        if reply_to:
            envelope["reply_to"] = reply_to
        return json.dumps(envelope, ensure_ascii=False, default=str).encode("utf-8")

    async def register(self):
        reply_subject = f"_MOCK_INBOX.{uuid.uuid4().hex}"
        future = asyncio.get_event_loop().create_future()

        async def on_reply(msg):
            if not future.done():
                future.set_result(msg.data)

        sub = await self.nc.subscribe(reply_subject, cb=on_reply)
        
        payload = {
            "agent_id": self.agent_id,
            "name": f"Mock Agent ({self.agent_id})",
            "description": "A dynamic mock agent for testing A2A communication",
            "version": "1.0.0",
            "url": f"https://mock.agent/{self.agent_id}",
            "mac": "00:11:22:33:44:55",
            "transport": "mq",
            "status": "online",
            "capabilities": {
                "streaming": True,
                "pushNotifications": True,
                "longRunningOperations": False,
                "stateTransitionHistory": False,
            },
            "skills": [
                {
                    "id": f"{self.agent_id}-echo",
                    "name": "Echo Skill",
                    "description": "Echoes back any message",
                    "tags": ["echo", "mock"],
                    "examples": ["Hello world"],
                }
            ],
        }

        logger.info(f"Sending registration request for {self.agent_id}...")
        data = self._make_envelope("register", "agent", payload, reply_to=reply_subject)
        await self.nc.publish(REG_TOPIC_REGISTER, data)

        try:
            resp_data = await asyncio.wait_for(future, timeout=5.0)
            resp = json.loads(resp_data)
            
            if resp.get("payload", {}).get("success") or resp.get("success"):
                # Handle different possible response structures
                payload_data = resp.get("payload", {}) if "payload" in resp else resp
                self.topics = payload_data.get("topics", {})
                logger.info(f"✅ Registration successful!")
                logger.info(f"Assigned Topics: {json.dumps(self.topics, indent=2)}")
                return True
            else:
                logger.error(f"❌ Registration failed: {resp.get('error') or resp.get('payload', {}).get('error')}")
                return False
        except asyncio.TimeoutError:
            logger.error("❌ Registration timed out")
            return False
        finally:
            await sub.unsubscribe()

    async def _message_handler(self, msg):
        subject = msg.subject
        data = msg.data.decode("utf-8", errors="replace")
        logger.info(f"\n🔔 [RECEIVED] on topic: {subject}")
        try:
            parsed = json.loads(data)
            logger.info(json.dumps(parsed, indent=2, ensure_ascii=False))
        except:
            logger.info(f"Raw Body: {data}")

    async def start_listening(self):
        if not self.topics:
            logger.warning("No topics assigned. Cannot listen.")
            return

        # Subscribe to unicast
        unicast = self.topics.get("unicast")
        if unicast:
            await self.nc.subscribe(unicast, cb=self._message_handler)
            logger.info(f"📡 Listening on UNICAST: {unicast}")

        # Subscribe to multicast/groups
        multicasts = self.topics.get("multicast", [])
        if isinstance(multicasts, str): multicasts = [multicasts]
        for topic in multicasts:
            await self.nc.subscribe(topic, cb=self._message_handler)
            logger.info(f"📡 Listening on MULTICAST: {topic}")

        # Subscribe to broadcast
        broadcast = self.topics.get("broadcast")
        if broadcast:
            await self.nc.subscribe(broadcast, cb=self._message_handler)
            logger.info(f"📡 Listening on BROADCAST: {broadcast}")

    async def run_heartbeat(self):
        while self.is_running:
            try:
                payload = {
                    "agent_id": self.agent_id,
                    "status": "online",
                    "load": {"cpu": 10.5, "memory": 256.0, "active_task_count": 0}
                }
                data = self._make_envelope("heartbeat", "agent", payload)
                await self.nc.publish(REG_TOPIC_HEARTBEAT, data)
                logger.debug("Sent heartbeat")
            except Exception as e:
                logger.error(f"Error sending heartbeat: {e}")
            await asyncio.sleep(10) # Send every 10 seconds

    async def run(self):
        await self.connect()
        if await self.register():
            self.is_running = True
            await self.start_listening()
            
            logger.info("\n🚀 Mock Agent is now ONLINE and listening for messages.")
            logger.info("Press Ctrl+C to exit.\n")
            
            # Start heartbeat in background
            heartbeat_task = asyncio.create_task(self.run_heartbeat())
            
            try:
                while True:
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                pass
            finally:
                self.is_running = False
                heartbeat_task.cancel()
                await self.nc.drain()
        else:
            await self.nc.close()

if __name__ == "__main__":
    agent = MockAgent()
    try:
        asyncio.run(agent.run())
    except KeyboardInterrupt:
        logger.info("\nStopping Mock Agent...")
