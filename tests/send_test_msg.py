#!/usr/bin/env python3
"""Test script: send test messages to NATS subjects using the RegistryEnvelope.

Reads NATS connection and token configuration from config/registry.yaml.

Usage:
    # Send a default broadcast message:
    PYTHONPATH=src python tests/send_test_msg.py

    # Send a custom message to a custom subject:
    PYTHONPATH=src python tests/send_test_msg.py a2a.agent.broadcast.all "测试消息内容"

    # Send a custom JSON payload or envelope to a subject:
    PYTHONPATH=src python tests/send_test_msg.py registry.agent.event.online '{"source": "custom-agent", "action": "online"}'
"""

import asyncio
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

import nats
import yaml

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "registry.yaml"


def load_test_config() -> dict:
    """Load NATS configuration from config/registry.yaml."""
    if not CONFIG_PATH.exists():
        return {}
    try:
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
    except Exception as e:
        print(f"Warning: Failed to load config from {CONFIG_PATH}: {e}")
        return {}


async def main():
    subject = sys.argv[1] if len(sys.argv) > 1 else "a2a.agent.broadcast.all"
    message = sys.argv[2] if len(sys.argv) > 2 else "Hello from the outside!"

    # Load NATS details from configuration
    config = load_test_config()
    mq_cfg = config.get("mq", {})
    nats_url = os.environ.get("AGENT_REGISTRY_NATS_URL") or mq_cfg.get("url") or "nats://127.0.0.1:4222"
    creds = mq_cfg.get("credentials", {})
    nats_token = os.environ.get("AGENT_REGISTRY_NATS_TOKEN") or creds.get("token")
    nats_user = creds.get("user")
    nats_pass = creds.get("password")

    # Connect to NATS
    options = {"servers": nats_url}
    if nats_token:
        options["token"] = nats_token
    elif nats_user and nats_pass:
        options["user"] = nats_user
        options["password"] = nats_pass
    # Fallback to hardcoded token if no config found (for backward compatibility)
    elif not config:
        options["token"] = "aiemas-a2a-XXNJz6gqFRX4Y9kqytISjczt7U1esMUcN9p+qUDZoZQ="

    print(f"Connecting to NATS at {nats_url}...")
    nc = await nats.connect(**options)

    # Structure the message as a valid RegistryEnvelope
    # Try to parse the input message as JSON
    try:
        parsed_message = json.loads(message)
    except Exception:
        parsed_message = None

    if isinstance(parsed_message, dict):
        # If they provided a JSON object, let's see if it's already an envelope or payload
        if "message_id" in parsed_message or "payload" in parsed_message:
            envelope = parsed_message
            # Provide defaults for missing RegistryEnvelope fields
            if "message_id" not in envelope:
                envelope["message_id"] = str(uuid.uuid4())
            if "request_id" not in envelope:
                envelope["request_id"] = str(uuid.uuid4())
            if "message_type" not in envelope:
                envelope["message_type"] = "req"
            if "timestamp" not in envelope:
                envelope["timestamp"] = int(time.time() * 1000)
            if "source" not in envelope:
                envelope["source"] = "test-sender"
            if "seq" not in envelope:
                envelope["seq"] = 0
            if "action" not in envelope:
                envelope["action"] = subject.split(".")[-1] if "." in subject else "announce"
            if "resource_type" not in envelope:
                envelope["resource_type"] = "agent"
            if "payload" not in envelope:
                envelope["payload"] = {"text": "Custom message"}
        else:
            # Standard dictionary but not an envelope, use it directly as the payload
            envelope = {
                "message_id": str(uuid.uuid4()),
                "request_id": str(uuid.uuid4()),
                "message_type": "req",
                "timestamp": int(time.time() * 1000),
                "source": "test-sender",
                "seq": 0,
                "action": subject.split(".")[-1] if "." in subject else "announce",
                "resource_type": "agent",
                "payload": parsed_message
            }
    else:
        # Plain text string. Wrap it inside a RegistryEnvelope
        envelope = {
            "message_id": str(uuid.uuid4()),
            "request_id": str(uuid.uuid4()),
            "message_type": "req",
            "timestamp": int(time.time() * 1000),
            "source": "test-sender",
            "seq": 0,
            "action": subject.split(".")[-1] if "." in subject else "announce",
            "resource_type": "agent",
            "payload": {"text": message}
        }

    # Determine if we should generate a reply_to subject for Request-Reply
    reply_to = None
    is_broadcast = "broadcast" in subject or "event" in subject
    is_heartbeat = "heartbeat" in subject

    if not is_broadcast and not is_heartbeat:
        if "reply_to" not in envelope or not envelope["reply_to"]:
            reply_to = f"_TEST_INBOX.{uuid.uuid4().hex}"
            envelope["reply_to"] = reply_to
        else:
            reply_to = envelope["reply_to"]
    else:
        if "reply_to" not in envelope:
            envelope["reply_to"] = None

    sub = None
    if reply_to:
        print(f"Subscribing to reply topic '{reply_to}'...")
        sub = await nc.subscribe(reply_to)

    print(f"Sending message to subject: {subject}...")
    print(f"Envelope Payload: {json.dumps(envelope, indent=2, ensure_ascii=False)}")
    await nc.publish(subject, json.dumps(envelope, ensure_ascii=False).encode("utf-8"))
    await nc.flush()

    if sub:
        print("Listening for response messages (timeout 60 seconds total)...")
        start_time = time.time()
        max_duration = 60.0

        while time.time() - start_time < max_duration:
            time_left = max_duration - (time.time() - start_time)
            if time_left <= 0:
                break
            try:
                msg = await sub.next_msg(timeout=time_left)
                data_str = msg.data.decode("utf-8")
                print("\n" + "="*80)
                print(f"Received Response on Subject '{msg.subject}':")
                parsed_res = {}
                try:
                    parsed_res = json.loads(data_str)
                    print(json.dumps(parsed_res, indent=2, ensure_ascii=False))
                    payload = parsed_res.get("payload", {})
                    if "text" in payload:
                        print(f"\nText Content:\n{payload['text']}")
                except Exception:
                    print(data_str)
                print("="*80 + "\n")

                # Stop waiting if action is complete
                if isinstance(parsed_res, dict) and parsed_res.get("action") == "complete":
                    print("Received complete message, stopping listener.")
                    break

            except asyncio.TimeoutError:
                print("Timeout waiting for response.")
                break
            except Exception as e:
                print(f"Error while receiving response: {e}")
                break

    await nc.close()
    print("Done.")


if __name__ == "__main__":
    asyncio.run(main())
