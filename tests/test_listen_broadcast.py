#!/usr/bin/env python3
"""Test script: listen to broadcast messages via NATS.

Reads NATS connection and topic configuration from config/registry.yaml.

Usage:
    # Listen to default broadcast subjects:
    PYTHONPATH=src python tests/test_listen_broadcast.py

    # Listen to custom/wildcard subjects:
    PYTHONPATH=src python tests/test_listen_broadcast.py --subjects "a2a.agent.broadcast.all,registry.agent.event.*"
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

import nats
import yaml

# ANSI Color Codes for Premium UI Aesthetics in Terminal
RESET = "\033[0m"
BOLD = "\033[1m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
WHITE = "\033[37m"

logger = logging.getLogger("test_listen_broadcast")

# ---------------------------------------------------------------------------
# Load configuration from registry.yaml
# ---------------------------------------------------------------------------
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "registry.yaml"


def load_test_config() -> dict:
    """Load NATS and topic configuration from config/registry.yaml."""
    import os
    import re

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

# Load config
_CONFIG = load_test_config()

_MQ = _CONFIG.get("mq", {})
NATS_URL = os.environ.get("AGENT_REGISTRY_NATS_URL") or _MQ.get("url") or "nats://127.0.0.1:4222"
_CREDS = _MQ.get("credentials", {})
NATS_TOKEN = os.environ.get("AGENT_REGISTRY_NATS_TOKEN") or _CREDS.get("token")
NATS_USER = _CREDS.get("user")
NATS_PASS = _CREDS.get("password")

_TOPICS_CFG = _CONFIG.get("registry", {}).get("topics", {})
DEFAULT_SUBJECTS = [
    "a2a.agent.broadcast.all",
    _TOPICS_CFG.get("agent_event_online", "registry.agent.event.online"),
    _TOPICS_CFG.get("agent_event_offline", "registry.agent.event.offline"),
]


async def connect_nats(url: str, token: str | None, user: str | None, password: str | None) -> nats.aio.client.Client:
    """Connect to NATS using the provided credentials."""
    options: dict = {"servers": url}
    if token:
        options["token"] = token
    if user and password:
        options["user"] = user
        options["password"] = password
    return await nats.connect(**options)


def format_msg_data(data: bytes) -> str:
    """Decode and pretty-print JSON payload."""
    try:
        parsed = json.loads(data)
        return json.dumps(parsed, indent=2, ensure_ascii=False)
    except Exception:
        return data.decode("utf-8", errors="replace")


def print_received_broadcast(subject: str, data: bytes) -> None:
    """Pretty-print an inbound broadcast message with a stunning terminal border."""
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    formatted_payload = format_msg_data(data)
    
    # Check if we have source/action details if it is an envelope
    source = "Unknown"
    action = "Unknown"
    message_id = "N/A"
    try:
        envelope = json.loads(data)
        if isinstance(envelope, dict):
            source = envelope.get("source", source)
            action = envelope.get("action", action)
            message_id = envelope.get("message_id", message_id)
    except Exception:
        pass

    # Print with nice ANSI colors and formatting
    print(f"\n{CYAN}{BOLD}╔══════════════════════════════════════════════════════════════════════════════╗{RESET}")
    print(f"{CYAN}{BOLD}║  📢  BROADCAST MESSAGE RECEIVED{RESET}")
    print(f"{CYAN}{BOLD}╚══════════════════════════════════════════════════════════════════════════════╝{RESET}")
    print(f"{BOLD}Subject:   {RESET}{GREEN}{subject}{RESET}")
    print(f"{BOLD}Time:      {RESET}{YELLOW}{timestamp}{RESET}")
    print(f"{BOLD}Source:    {RESET}{MAGENTA}{source}{RESET}")
    print(f"{BOLD}Action:    {RESET}{BLUE}{action}{RESET}")
    print(f"{BOLD}Msg ID:    {RESET}{WHITE}{message_id}{RESET}")
    print(f"{CYAN}────────────────────────────────────────────────────────────────────────────────{RESET}")
    print(f"{formatted_payload}")
    print(f"{CYAN}════════════════════════════════════════════════════════════════════════════════{RESET}\n")


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Listen to broadcast messages on NATS topics.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--subjects",
        help="Comma-separated list of NATS subjects to subscribe to. Defaults to standard broadcast events.",
    )
    parser.add_argument(
        "--url",
        default=NATS_URL,
        help=f"NATS server URL (default: {NATS_URL})",
    )
    parser.add_argument(
        "--token",
        default=NATS_TOKEN,
        help="NATS token",
    )
    args = parser.parse_args()

    # Determine subjects to subscribe to
    if args.subjects:
        subjects = [s.strip() for s in args.subjects.split(",") if s.strip()]
    else:
        subjects = DEFAULT_SUBJECTS

    print(f"\n{BLUE}{BOLD}🚀  Agent Registry — NATS Broadcast Listener{RESET}")
    print(f"{BLUE}────────────────────────────────────────────────────────────────────────────────{RESET}")
    print(f"{BOLD}NATS URL:    {RESET}{YELLOW}{args.url}{RESET}")
    print(f"{BOLD}Subjects:    {RESET}")
    for idx, subject in enumerate(subjects, 1):
        print(f"  {idx}. {GREEN}{subject}{RESET}")
    print(f"{BLUE}────────────────────────────────────────────────────────────────────────────────{RESET}")

    # Proactive warning for NATS wildcard usage
    has_single_token_wildcard = any("*" in s for s in subjects)
    if has_single_token_wildcard:
        print(f"{YELLOW}{BOLD}⚠️  NATS WILDCARD NOTICE:{RESET}")
        print(f"   In NATS, the {YELLOW}'*'{RESET} wildcard matches exactly {BOLD}ONE{RESET} token.")
        print(f"   For example, {YELLOW}'registry.*'{RESET} matches 'registry.agent', but {RED}NOT{RESET} 'registry.agent.event.online'.")
        print(f"   To match multiple nested levels or any sub-topics, use the {GREEN}'>'{RESET} wildcard instead.")
        print(f"   Try: {GREEN}registry.>{RESET} or {GREEN}a2a.>{RESET}\n")
        print(f"{BLUE}────────────────────────────────────────────────────────────────────────────────{RESET}")
    
    print(f"Connecting to NATS...")
    try:
        nc = await connect_nats(args.url, args.token, NATS_USER, NATS_PASS)
        print(f"{GREEN}✅ Connected to NATS!{RESET}\n")
    except Exception as e:
        print(f"{RED}❌ Failed to connect to NATS at {args.url}: {e}{RESET}")
        sys.exit(1)

    subscriptions = []

    # Subscribe callback
    def make_cb(sub_name: str):
        async def cb(msg):
            try:
                envelope = json.loads(msg.data)
                if isinstance(envelope, dict) and envelope.get("action") == "heartbeat":
                    return
            except Exception:
                pass
            print_received_broadcast(msg.subject, msg.data)
        return cb

    # Subscribe to each subject
    for s in subjects:
        try:
            sub = await nc.subscribe(s, cb=make_cb(s))
            subscriptions.append(sub)
            print(f"Subscribed to: {GREEN}{s}{RESET}")
        except Exception as e:
            print(f"{RED}❌ Failed to subscribe to {s}: {e}{RESET}")

    if not subscriptions:
        print(f"{RED}❌ No successful subscriptions. Exiting.{RESET}")
        await nc.close()
        sys.exit(1)

    print(f"\n{YELLOW}{BOLD}👀 Listening for broadcast messages. Press Ctrl+C to exit...{RESET}\n")

    try:
        while True:
            await asyncio.sleep(1)
    except KeyboardInterrupt:
        print(f"\n{YELLOW}Stopping listener and cleaning up...{RESET}")
    finally:
        # Unsubscribe all
        for sub in subscriptions:
            try:
                await sub.unsubscribe()
            except Exception:
                pass
        await nc.drain()
        await nc.close()
        print(f"{GREEN}👋 Disconnected cleanly from NATS. Bye!{RESET}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
