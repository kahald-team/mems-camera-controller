from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


class _Subscription:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=300)
        self.dropped = False


class EventHub:
    def __init__(self) -> None:
        self._subscribers: dict[str, _Subscription] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = asyncio.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    async def subscribe(self, keepalive: float | None = None) -> AsyncIterator[dict[str, Any] | None]:
        """Yield published events; with ``keepalive``, yield None after that many idle seconds."""
        subscriber_id = str(uuid4())
        subscription = _Subscription()
        async with self._lock:
            self._subscribers[subscriber_id] = subscription
        try:
            while True:
                try:
                    event = await asyncio.wait_for(subscription.queue.get(), keepalive)
                except asyncio.TimeoutError:
                    yield None
                    continue
                # A dropped subscriber ends its stream instead of replaying a stale
                # backlog; the client reconnects and receives a fresh state snapshot.
                if subscription.dropped:
                    return
                yield event
        finally:
            async with self._lock:
                self._subscribers.pop(subscriber_id, None)

    async def publish_async(self, event: dict[str, Any]) -> None:
        payload = {
            "server_ts": datetime.now(timezone.utc).isoformat(),
            **event,
        }
        dead: list[str] = []
        async with self._lock:
            subscribers = list(self._subscribers.items())
        for subscriber_id, subscription in subscribers:
            try:
                subscription.queue.put_nowait(payload)
            except asyncio.QueueFull:
                subscription.dropped = True
                dead.append(subscriber_id)
        if dead:
            async with self._lock:
                for subscriber_id in dead:
                    self._subscribers.pop(subscriber_id, None)

    def publish(self, event: dict[str, Any]) -> None:
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.publish_async(event), self._loop)


event_hub = EventHub()
