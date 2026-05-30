from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.websocket_manager import manager

router = APIRouter(tags=["websockets"])


@router.websocket("/ws/metrics/{server_id}")
async def ws_metrics(server_id: int, websocket: WebSocket) -> None:
    await manager.connect(server_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(server_id, websocket)
