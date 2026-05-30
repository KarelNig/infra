"""
TDD suite for Stage 4: Alert and Incident API endpoints.

Isolation strategy: minimal FastAPI apps (no lifespan) + dependency_overrides
to inject MagicMock repositories. No DB connections needed.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.alerts import router as alerts_router
from app.api.dependencies import get_alert_rule_repository, get_incident_repository
from app.api.incidents import router as incidents_router
from app.domain.models import AlertSeverity, IncidentStatus
from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.orm_models import AlertRuleORM, IncidentORM


# ---------------------------------------------------------------------------
# Helpers: build transient ORM objects without a DB session
# ---------------------------------------------------------------------------

def _rule_orm(
    id: int = 1,
    server_id: int = 1,
    metric: str = "cpu_usage",
    threshold_pct: float = 85.0,
    operator: str = ">",
    window_minutes: int = 5,
    severity: str = "critical",
    enabled: bool = True,
) -> AlertRuleORM:
    return AlertRuleORM(
        id=id, server_id=server_id, metric=metric,
        threshold_pct=threshold_pct, operator=operator,
        window_minutes=window_minutes, severity=severity, enabled=enabled,
    )


def _incident_orm(
    id: int = 10,
    server_id: int = 1,
    rule_id: int = 1,
    message: str = "cpu_usage > 85.0% (current: 90.0%)",
    severity: str = "critical",
    status: str = "open",
    triggered_at: datetime = datetime(2024, 1, 15, 10, 0, 0, tzinfo=timezone.utc),
    resolved_at: datetime | None = None,
) -> IncidentORM:
    return IncidentORM(
        id=id, server_id=server_id, rule_id=rule_id,
        message=message, severity=severity, status=status,
        triggered_at=triggered_at, resolved_at=resolved_at,
    )


# ---------------------------------------------------------------------------
# Minimal test apps — separate apps for alerts vs incidents
# ---------------------------------------------------------------------------

_alerts_app = FastAPI()
_alerts_app.include_router(alerts_router)

_incidents_app = FastAPI()
_incidents_app.include_router(incidents_router)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_rule_repo() -> MagicMock:
    repo = MagicMock(spec=AlertRuleRepository)
    repo.create = AsyncMock()
    repo.list_all = AsyncMock(return_value=[])
    repo.delete = AsyncMock(return_value=True)
    return repo


@pytest.fixture
def mock_incident_repo() -> MagicMock:
    repo = MagicMock(spec=IncidentRepository)
    repo.list_all = AsyncMock(return_value=[])
    repo.acknowledge_incident = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def alerts_client(mock_rule_repo):
    _alerts_app.dependency_overrides[get_alert_rule_repository] = lambda: mock_rule_repo
    yield mock_rule_repo
    _alerts_app.dependency_overrides.clear()


@pytest.fixture
def incidents_client(mock_incident_repo):
    _incidents_app.dependency_overrides[get_incident_repository] = lambda: mock_incident_repo
    yield mock_incident_repo
    _incidents_app.dependency_overrides.clear()


# ===========================================================================
# POST /alerts/
# ===========================================================================

@pytest.mark.asyncio
async def test_create_alert_rule_returns_201(alerts_client):
    rule = _rule_orm()
    alerts_client.create.return_value = rule

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.post("/alerts/", json={
            "server_id": 1, "metric": "cpu_usage", "threshold_pct": 85.0,
            "operator": ">", "window_minutes": 5, "severity": "critical",
        })

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["metric"] == "cpu_usage"
    assert body["severity"] == "critical"


@pytest.mark.asyncio
async def test_create_alert_rule_calls_repo(alerts_client):
    alerts_client.create.return_value = _rule_orm(server_id=7, threshold_pct=70.0)

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        await c.post("/alerts/", json={
            "server_id": 7, "metric": "memory_usage", "threshold_pct": 70.0,
            "operator": ">=", "window_minutes": 10, "severity": "warning",
        })

    alerts_client.create.assert_awaited_once()
    payload = alerts_client.create.call_args.args[0]
    assert payload.server_id == 7
    assert payload.metric == "memory_usage"


@pytest.mark.asyncio
async def test_create_alert_rule_invalid_threshold_returns_422(alerts_client):
    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.post("/alerts/", json={
            "server_id": 1, "metric": "cpu_usage", "threshold_pct": 150.0,
            "operator": ">", "severity": "critical",
        })

    assert response.status_code == 422


# ===========================================================================
# GET /alerts/
# ===========================================================================

@pytest.mark.asyncio
async def test_list_alert_rules_empty(alerts_client):
    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.get("/alerts/")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_list_alert_rules_returns_all(alerts_client):
    alerts_client.list_all.return_value = [_rule_orm(id=1), _rule_orm(id=2, server_id=2)]

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.get("/alerts/")

    assert response.status_code == 200
    assert len(response.json()) == 2


@pytest.mark.asyncio
async def test_list_alert_rules_server_id_filter(alerts_client):
    alerts_client.list_all.return_value = [_rule_orm(server_id=3)]

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.get("/alerts/?server_id=3")

    assert response.status_code == 200
    alerts_client.list_all.assert_awaited_once_with(server_id=3)


@pytest.mark.asyncio
async def test_list_alert_rules_no_filter_passes_none(alerts_client):
    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        await c.get("/alerts/")

    alerts_client.list_all.assert_awaited_once_with(server_id=None)


# ===========================================================================
# DELETE /alerts/{rule_id}
# ===========================================================================

@pytest.mark.asyncio
async def test_delete_alert_rule_returns_204(alerts_client):
    alerts_client.delete.return_value = True

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.delete("/alerts/1")

    assert response.status_code == 204


@pytest.mark.asyncio
async def test_delete_alert_rule_not_found_returns_404(alerts_client):
    alerts_client.delete.return_value = False

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        response = await c.delete("/alerts/999")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_delete_alert_rule_calls_repo_with_id(alerts_client):
    alerts_client.delete.return_value = True

    async with AsyncClient(transport=ASGITransport(app=_alerts_app), base_url="http://test") as c:
        await c.delete("/alerts/42")

    alerts_client.delete.assert_awaited_once_with(42)


# ===========================================================================
# GET /incidents/
# ===========================================================================

@pytest.mark.asyncio
async def test_list_incidents_empty(incidents_client):
    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_list_incidents_returns_data(incidents_client):
    incidents_client.list_all.return_value = [_incident_orm(id=1), _incident_orm(id=2)]

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/")

    assert response.status_code == 200
    assert len(response.json()) == 2


@pytest.mark.asyncio
async def test_list_incidents_status_filter(incidents_client):
    incidents_client.list_all.return_value = []

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/?status=open")

    assert response.status_code == 200
    call_kwargs = incidents_client.list_all.call_args.kwargs
    assert call_kwargs["status"] == IncidentStatus.OPEN


@pytest.mark.asyncio
async def test_list_incidents_server_id_filter(incidents_client):
    incidents_client.list_all.return_value = []

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/?server_id=5")

    assert response.status_code == 200
    call_kwargs = incidents_client.list_all.call_args.kwargs
    assert call_kwargs["server_id"] == 5


@pytest.mark.asyncio
async def test_list_incidents_invalid_status_returns_422(incidents_client):
    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/?status=unknown")

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_incidents_response_shape(incidents_client):
    inc = _incident_orm(id=5, server_id=2, rule_id=3, severity="warning", status="acknowledged")
    incidents_client.list_all.return_value = [inc]

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.get("/incidents/")

    body = response.json()[0]
    assert body["id"] == 5
    assert body["server_id"] == 2
    assert body["rule_id"] == 3
    assert body["severity"] == "warning"
    assert body["status"] == "acknowledged"
    assert body["resolved_at"] is None


# ===========================================================================
# POST /incidents/{incident_id}/acknowledge
# ===========================================================================

@pytest.mark.asyncio
async def test_acknowledge_incident_returns_200(incidents_client):
    inc = _incident_orm(id=10, status="acknowledged")
    incidents_client.acknowledge_incident.return_value = inc

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.post("/incidents/10/acknowledge")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == 10
    assert body["status"] == "acknowledged"


@pytest.mark.asyncio
async def test_acknowledge_incident_not_found_returns_404(incidents_client):
    incidents_client.acknowledge_incident.return_value = None

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        response = await c.post("/incidents/999/acknowledge")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_acknowledge_incident_calls_repo_with_id(incidents_client):
    incidents_client.acknowledge_incident.return_value = _incident_orm(id=7, status="acknowledged")

    async with AsyncClient(transport=ASGITransport(app=_incidents_app), base_url="http://test") as c:
        await c.post("/incidents/7/acknowledge")

    incidents_client.acknowledge_incident.assert_awaited_once_with(7)
