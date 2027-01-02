import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

logger = logging.getLogger(__name__)


class EventBroker:
    """In-process async Server-Sent Events broker for live portal synchronization.

    Broadcasts lightweight invalidation events (never secrets) whenever admin or
    payment state changes occur so both Customer and Admin portals refresh in <1s.
    """

    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        # The stream is public, so only the event name leaves the server. Callers may pass
        # context for readability; it is deliberately dropped (no ids, names or titles).
        message = {
            "type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if not self._subscribers:
            return
        if self._loop and self._loop.is_running():
            for queue in list(self._subscribers):
                self._loop.call_soon_threadsafe(self._safe_put, queue, message)
        else:
            for queue in list(self._subscribers):
                self._safe_put(queue, message)

    @staticmethod
    def _safe_put(queue: asyncio.Queue[dict[str, Any]], message: dict[str, Any]) -> None:
        try:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(message)
        except Exception:
            logger.debug("Failed to enqueue SSE event", exc_info=True)

    async def subscribe(self) -> AsyncGenerator[str, None]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        try:
            yield f"event: connected\ndata: {json.dumps({'ok': True})}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield f"event: {msg['type']}\ndata: {json.dumps(msg)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            self._subscribers.discard(queue)


event_broker = EventBroker()
