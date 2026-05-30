from collections import defaultdict

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[int, list[WebSocket]] = defaultdict(list)

    async def connect(self, server_id: int, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[server_id].append(websocket)

    def disconnect(self, server_id: int, websocket: WebSocket) -> None:
        conns = self._connections.get(server_id, [])
        if websocket in conns:
            conns.remove(websocket)

    async def broadcast_to_server(self, server_id: int, message: dict) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._connections.get(server_id, [])):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(server_id, ws)


manager = ConnectionManager()
