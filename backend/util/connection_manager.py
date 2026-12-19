from typing import Dict, List
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, List[WebSocket]] = {}

    async def connect(self, session_id: str, websocket: WebSocket):
        await websocket.accept()
        self.register(session_id, websocket)

    def register(self, session_id: str, websocket: WebSocket):
        if session_id not in self.active_connections:
            self.active_connections[session_id] = []
        self.active_connections[session_id].append(websocket)

    def disconnect(self, session_id: str, websocket: WebSocket):
        connections = self.active_connections.get(session_id)
        if not connections:
            return
        if websocket in connections:
            connections.remove(websocket)
        if not connections:
            del self.active_connections[session_id]

    def is_connected(self, session_id: str) -> bool:
        return bool(self.active_connections.get(session_id))

    async def send_json(self, session_id: str, message: dict):
        connections = list(self.active_connections.get(session_id, []))
        stale: List[WebSocket] = []
        for connection in connections:
            try:
                await connection.send_json(message)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(session_id, connection)

    async def send_to_session(self, session_id: str, message: str):
        connections = list(self.active_connections.get(session_id, []))
        stale: List[WebSocket] = []
        for connection in connections:
            try:
                await connection.send_text(message)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(session_id, connection)

    async def broadcast(self, session_ids: List[str], message: dict, exclude: str | None = None):
        for session_id in session_ids:
            if exclude is not None and session_id == exclude:
                continue
            await self.send_json(session_id, message)
