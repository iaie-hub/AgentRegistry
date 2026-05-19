"""Lightweight in-memory SSE pub/sub bus.

Bridges NATS discussion/cowork messages to browser EventSource clients.
Each key (discussion_id or task_id) maps to a list of asyncio queues,
one per connected SSE client. Published data is broadcast to all queues;
full queues are silently dropped and removed.
"""

import asyncio
from collections import defaultdict


class SseBus:
    """Thread-safe asyncio pub/sub bus for Server-Sent Events streaming."""

    def __init__(self) -> None:
        self._queues: dict[str, list[asyncio.Queue[str]]] = defaultdict(list)

    def subscribe(self, key: str) -> "asyncio.Queue[str]":
        """Register a new SSE client queue for *key* and return it."""
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._queues[key].append(q)
        return q

    def unsubscribe(self, key: str, q: "asyncio.Queue[str]") -> None:
        """Remove a client queue when the SSE connection closes."""
        lst = self._queues.get(key)
        if lst and q in lst:
            lst.remove(q)

    async def publish(self, key: str, data: str) -> None:
        """Broadcast *data* to all queues subscribed to *key*.

        Queues that are full are silently dropped and unsubscribed — the
        client is too slow or already disconnected.
        """
        dead: list[asyncio.Queue[str]] = []
        for q in list(self._queues.get(key, [])):
            try:
                q.put_nowait(data)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self.unsubscribe(key, q)
