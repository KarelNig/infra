"""
Stage 5: WebSocket ConnectionManager unit tests + endpoint integration tests.

Unit tests mock the WebSocket object directly (no HTTP server needed).
Integration tests use starlette.testclient.TestClient which runs the ASGI app
in a background thread, allowing WS and HTTP to run concurrently.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app.api.dependencies import get_metric_repository
from app.api.metrics import router as metrics_router
from app.api.ws import router as ws_router
from app.infrastructure.metric_repository import MetricRepository
from app.services.websocket_manager import ConnectionManager


# ---------------------------------------------------------------------------
# Minimal test app — no lifespan, no real DB connections
# ---------------------------------------------------------------------------

_app = FastAPI()
_app.include_router(ws_router)
_app.include_router(metrics_router)


@pytest.fixture(autouse=True)
def mock_metric_repo():
    mock = MagicMock(spec=MetricRepository)
    mock.save = AsyncMock()
    _app.dependency_overrides[get_metric_repository] = lambda: mock
    yield mock
    _app.dependency_overrides.clear()


# ===========================================================================
# ConnectionManager — unit tests (no HTTP)
# ===========================================================================

@pytest.mark.asyncio
async def test_connect_registers_websocket():
    ws = AsyncMock()
    mgr = ConnectionManager()
    await mgr.connect(server_id=1, websocket=ws)
    assert ws in mgr._connections[1]
    ws.accept.assert_awaited_once()


@pytest.mark.asyncio
async def test_disconnect_removes_websocket():
    ws = AsyncMock()
    mgr = ConnectionManager()
    await mgr.connect(server_id=1, websocket=ws)
    mgr.disconnect(server_id=1, websocket=ws)
    assert ws not in mgr._connections[1]


@pytest.mark.asyncio
async def test_disconnect_unknown_ws_is_noop():
    ws = AsyncMock()
    mgr = ConnectionManager()
    mgr.disconnect(server_id=99, websocket=ws)  # must not raise


@pytest.mark.asyncio
async def test_broadcast_sends_to_all_clients_on_server():
    ws1, ws2 = AsyncMock(), AsyncMock()
    mgr = ConnectionManager()
    await mgr.connect(1, ws1)
    await mgr.connect(1, ws2)
    await mgr.broadcast_to_server(1, {"server_id": 1, "cpu_usage": 75.0})
    ws1.send_json.assert_awaited_once_with({"server_id": 1, "cpu_usage": 75.0})
    ws2.send_json.assert_awaited_once_with({"server_id": 1, "cpu_usage": 75.0})


@pytest.mark.asyncio
async def test_broadcast_does_not_send_to_other_servers():
    ws1, ws2 = AsyncMock(), AsyncMock()
    mgr = ConnectionManager()
    await mgr.connect(1, ws1)
    await mgr.connect(2, ws2)
    await mgr.broadcast_to_server(1, {"server_id": 1})
    ws1.send_json.assert_awaited_once()
    ws2.send_json.assert_not_awaited()


@pytest.mark.asyncio
async def test_broadcast_removes_dead_connections():
    ws_dead, ws_alive = AsyncMock(), AsyncMock()
    ws_dead.send_json.side_effect = RuntimeError("connection closed")
    mgr = ConnectionManager()
    await mgr.connect(1, ws_dead)
    await mgr.connect(1, ws_alive)
    await mgr.broadcast_to_server(1, {"x": 1})
    assert ws_dead not in mgr._connections[1]
    assert ws_alive in mgr._connections[1]


@pytest.mark.asyncio
async def test_broadcast_to_server_with_no_clients_is_noop():
    mgr = ConnectionManager()
    await mgr.broadcast_to_server(99, {"server_id": 99})  # must not raise


# ===========================================================================
# WebSocket endpoint — integration tests via TestClient
# ===========================================================================

def test_ws_endpoint_accepts_connection():
    with TestClient(_app) as client:
        with client.websocket_connect("/ws/metrics/1"):
            pass  # connection accepted without error


def test_ws_receives_broadcast_when_metric_is_posted():
    with TestClient(_app) as client:
        with client.websocket_connect("/ws/metrics/1") as ws:
            client.post("/metrics/", json={
                "server_id": 1,
                "cpu_usage": 75.5,
                "memory_usage": 60.3,
                "timestamp": "2024-01-15T10:00:00",
            })
            msg = ws.receive_json()

    assert msg["server_id"] == 1
    assert msg["cpu_usage"] == 75.5
    assert msg["memory_usage"] == 60.3


def test_multiple_clients_on_same_server_both_receive_broadcast():
    with TestClient(_app) as client:
        with client.websocket_connect("/ws/metrics/2") as ws1:
            with client.websocket_connect("/ws/metrics/2") as ws2:
                client.post("/metrics/", json={
                    "server_id": 2,
                    "cpu_usage": 50.0,
                    "memory_usage": 40.0,
                    "timestamp": "2024-01-15T11:00:00",
                })
                msg1 = ws1.receive_json()
                msg2 = ws2.receive_json()

    assert msg1["server_id"] == 2
    assert msg2["server_id"] == 2


def test_metric_post_still_returns_201_with_no_ws_clients():
    with TestClient(_app) as client:
        response = client.post("/metrics/", json={
            "server_id": 99,
            "cpu_usage": 30.0,
            "memory_usage": 20.0,
            "timestamp": "2024-01-15T12:00:00",
        })
    assert response.status_code == 201
    assert response.json() == {"status": "saved"}
