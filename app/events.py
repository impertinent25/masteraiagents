import asyncio
import json
from collections import deque
from datetime import datetime, timezone
from typing import Any, AsyncGenerator


class SymbiosisBus:
    def __init__(self, max_history: int = 80):
        self._history: deque[dict[str, Any]] = deque(maxlen=max_history)
        self._subscribers: set[asyncio.Queue] = set()
        self.active_mind: dict[str, Any] | None = None

    def publish(
        self,
        event_type: str,
        source: str,
        target: str,
        message: str,
        mission_id: int | None = None,
        stage: str = "idle",
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        evt = {
            "id": len(self._history) + 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "type": event_type,
            "source": source,
            "target": target,
            "message": message,
            "mission_id": mission_id,
            "stage": stage,
            "meta": meta or {},
        }
        if stage in {"routing", "rag_retrieval", "llm_inference", "cross_review"}:
            self.active_mind = {
                "source": source,
                "target": target,
                "stage": stage,
                "mission_id": mission_id,
                "message": message,
                "started_at": evt["timestamp"],
            }
        elif stage in {"completed", "failed", "awaiting_approval", "idle"}:
            self.active_mind = None

        if event_type != "chat_token":
            self._history.append(evt)
        for q in list(self._subscribers):
            try:
                q.put_nowait(evt)
            except asyncio.QueueFull:
                pass
        return evt

    def recent(self, limit: int = 40) -> list[dict[str, Any]]:
        items = list(self._history)
        return items[-limit:]

    async def subscribe(self) -> AsyncGenerator[str, None]:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._subscribers.add(q)
        try:
            yield f"data: {json.dumps({'type': 'snapshot', 'active_mind': self.active_mind, 'recent': self.recent(25)}, ensure_ascii=False)}\n\n"
            while True:
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                except asyncio.TimeoutError:
                    yield f"data: {json.dumps({'type': 'heartbeat', 'active_mind': self.active_mind})}\n\n"
        finally:
            self._subscribers.discard(q)


bus = SymbiosisBus()
