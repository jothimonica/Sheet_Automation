from collections import defaultdict
from contextlib import suppress

from fastapi import WebSocket


class JobWebSocketManager:
    """Tracks WebSocket subscribers per job_id for live progress streaming."""

    def __init__(self) -> None:
        self._connections: dict[str, list[WebSocket]] = defaultdict(list)

    async def connect(self, job_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[job_id].append(websocket)

    def disconnect(self, job_id: str, websocket: WebSocket) -> None:
        conns = self._connections.get(job_id)
        if conns and websocket in conns:
            conns.remove(websocket)
        if not conns:
            self._connections.pop(job_id, None)

    async def broadcast(self, job_id: str, payload: dict) -> None:
        conns = list(self._connections.get(job_id, []))
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                with suppress(Exception):
                    self.disconnect(job_id, ws)


ws_manager = JobWebSocketManager()
