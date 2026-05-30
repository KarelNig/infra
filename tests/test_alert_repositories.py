"""
TDD suite for Stage 2: AlertRuleRepository and IncidentRepository.

Uses SQLite in-memory (aiosqlite + StaticPool) so no real PostgreSQL is needed.
StaticPool ensures create_all and every session share the same connection,
which is required for SQLite in-memory databases.
"""
from datetime import datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.domain.models import (
    AlertMetric,
    AlertOperator,
    AlertRuleCreate,
    AlertSeverity,
    IncidentCreate,
    IncidentStatus,
)
from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.database import Base
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.orm_models import AlertRuleORM, IncidentORM  # noqa: F401

# ---------------------------------------------------------------------------
# Sentinel datetimes (naive — SQLite does not preserve timezone info)
# ---------------------------------------------------------------------------
T0 = datetime(2024, 1, 15, 10, 0, 0)
T1 = datetime(2024, 1, 15, 11, 0, 0)
T2 = datetime(2024, 1, 15, 12, 0, 0)


# ---------------------------------------------------------------------------
# Async SQLite fixture — fresh in-memory DB per test
# ---------------------------------------------------------------------------

@pytest.fixture
async def session() -> AsyncSession:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        yield s

    await engine.dispose()


# ---------------------------------------------------------------------------
# Helper factories (keep tests DRY without deep fixture chains)
# ---------------------------------------------------------------------------

def _rule(
    server_id: int = 1,
    metric: AlertMetric = AlertMetric.CPU,
    threshold_pct: float = 85.0,
    operator: AlertOperator = AlertOperator.GT,
    severity: AlertSeverity = AlertSeverity.CRITICAL,
    enabled: bool = True,
) -> AlertRuleCreate:
    return AlertRuleCreate(
        server_id=server_id,
        metric=metric,
        threshold_pct=threshold_pct,
        operator=operator,
        severity=severity,
        enabled=enabled,
    )


def _incident(
    rule_id: int,
    server_id: int = 1,
    triggered_at: datetime = T0,
) -> IncidentCreate:
    return IncidentCreate(
        server_id=server_id,
        rule_id=rule_id,
        message="CPU exceeded 85%",
        severity=AlertSeverity.CRITICAL,
        triggered_at=triggered_at,
    )


# ===========================================================================
# AlertRuleRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_create_rule_persists_all_fields(session):
    repo = AlertRuleRepository(session)
    rule = await repo.create(_rule(
        server_id=2,
        metric=AlertMetric.MEMORY,
        threshold_pct=90.0,
        operator=AlertOperator.GTE,
        severity=AlertSeverity.WARNING,
        enabled=False,
    ))

    assert rule.id is not None
    assert rule.server_id == 2
    assert rule.metric == "memory_usage"
    assert rule.threshold_pct == 90.0
    assert rule.operator == ">="
    assert rule.severity == "warning"
    assert rule.enabled is False


@pytest.mark.asyncio
async def test_create_rule_default_window_is_5_minutes(session):
    repo = AlertRuleRepository(session)
    rule = await repo.create(_rule())
    assert rule.window_minutes == 5


@pytest.mark.asyncio
async def test_get_by_id_returns_correct_rule(session):
    repo = AlertRuleRepository(session)
    created = await repo.create(_rule(server_id=3))
    fetched = await repo.get_by_id(created.id)

    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.server_id == 3


@pytest.mark.asyncio
async def test_get_by_id_returns_none_for_missing(session):
    repo = AlertRuleRepository(session)
    result = await repo.get_by_id(9999)
    assert result is None


@pytest.mark.asyncio
async def test_list_enabled_excludes_disabled_rules(session):
    repo = AlertRuleRepository(session)
    await repo.create(_rule(server_id=1, enabled=True))
    await repo.create(_rule(server_id=2, enabled=False))
    await repo.create(_rule(server_id=3, enabled=True))

    result = await repo.list_enabled()

    assert len(result) == 2
    assert all(r.enabled is True for r in result)


@pytest.mark.asyncio
async def test_list_enabled_returns_empty_when_all_disabled(session):
    repo = AlertRuleRepository(session)
    await repo.create(_rule(enabled=False))

    result = await repo.list_enabled()
    assert result == []


@pytest.mark.asyncio
async def test_list_all_returns_every_rule_regardless_of_enabled(session):
    repo = AlertRuleRepository(session)
    await repo.create(_rule(server_id=1, enabled=True))
    await repo.create(_rule(server_id=2, enabled=False))

    result = await repo.list_all()
    assert len(result) == 2


@pytest.mark.asyncio
async def test_delete_existing_rule_returns_true_and_removes_it(session):
    repo = AlertRuleRepository(session)
    rule = await repo.create(_rule())

    deleted = await repo.delete(rule.id)

    assert deleted is True
    assert await repo.get_by_id(rule.id) is None


@pytest.mark.asyncio
async def test_delete_nonexistent_rule_returns_false(session):
    repo = AlertRuleRepository(session)
    result = await repo.delete(9999)
    assert result is False


# ===========================================================================
# IncidentRepository
# ===========================================================================

@pytest.mark.asyncio
async def test_create_incident_status_is_open(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    incident = await repo.create(_incident(rule_id=rule.id))

    assert incident.id is not None
    assert incident.status == IncidentStatus.OPEN
    assert incident.resolved_at is None


@pytest.mark.asyncio
async def test_create_incident_persists_all_fields(session):
    rule = await AlertRuleRepository(session).create(_rule(server_id=5))
    repo = IncidentRepository(session)

    incident = await repo.create(IncidentCreate(
        server_id=5,
        rule_id=rule.id,
        message="Memory critical",
        severity=AlertSeverity.CRITICAL,
        triggered_at=T0,
    ))

    assert incident.server_id == 5
    assert incident.rule_id == rule.id
    assert incident.message == "Memory critical"
    assert incident.severity == "critical"
    assert incident.triggered_at == T0


@pytest.mark.asyncio
async def test_get_open_for_rule_finds_open_incident(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)
    created = await repo.create(_incident(rule_id=rule.id, server_id=1))

    found = await repo.get_open_for_rule(server_id=1, rule_id=rule.id)

    assert found is not None
    assert found.id == created.id


@pytest.mark.asyncio
async def test_get_open_for_rule_returns_none_after_resolve(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)
    incident = await repo.create(_incident(rule_id=rule.id))
    await repo.resolve_incident(incident.id, resolved_at=T1)

    found = await repo.get_open_for_rule(server_id=1, rule_id=rule.id)
    assert found is None


@pytest.mark.asyncio
async def test_get_open_for_rule_returns_none_when_no_incident(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    found = await repo.get_open_for_rule(server_id=99, rule_id=rule.id)
    assert found is None


@pytest.mark.asyncio
async def test_get_open_incidents_for_server_returns_only_open(session):
    rule1 = await AlertRuleRepository(session).create(_rule())
    rule2 = await AlertRuleRepository(session).create(_rule(metric=AlertMetric.MEMORY))
    repo = IncidentRepository(session)

    await repo.create(_incident(rule_id=rule1.id, server_id=1, triggered_at=T0))
    await repo.create(_incident(rule_id=rule2.id, server_id=1, triggered_at=T1))
    await repo.create(_incident(rule_id=rule1.id, server_id=2, triggered_at=T0))
    to_resolve = await repo.create(_incident(rule_id=rule1.id, server_id=1, triggered_at=T2))
    await repo.resolve_incident(to_resolve.id, resolved_at=T2)

    result = await repo.get_open_incidents_for_server(server_id=1)

    assert len(result) == 2
    assert all(i.server_id == 1 for i in result)
    assert all(i.status == IncidentStatus.OPEN for i in result)


@pytest.mark.asyncio
async def test_resolve_incident_sets_status_and_resolved_at(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)
    incident = await repo.create(_incident(rule_id=rule.id))

    resolved = await repo.resolve_incident(incident.id, resolved_at=T1)

    assert resolved is not None
    assert resolved.status == IncidentStatus.RESOLVED
    assert resolved.resolved_at == T1


@pytest.mark.asyncio
async def test_resolve_nonexistent_incident_returns_none(session):
    repo = IncidentRepository(session)
    result = await repo.resolve_incident(9999, resolved_at=T1)
    assert result is None


@pytest.mark.asyncio
async def test_acknowledge_incident_sets_status(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)
    incident = await repo.create(_incident(rule_id=rule.id))

    acked = await repo.acknowledge_incident(incident.id)

    assert acked is not None
    assert acked.status == IncidentStatus.ACKNOWLEDGED
    assert acked.resolved_at is None


@pytest.mark.asyncio
async def test_acknowledge_nonexistent_incident_returns_none(session):
    repo = IncidentRepository(session)
    result = await repo.acknowledge_incident(9999)
    assert result is None


@pytest.mark.asyncio
async def test_list_all_no_filters_returns_all_incidents(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    await repo.create(_incident(rule_id=rule.id, triggered_at=T0))
    await repo.create(_incident(rule_id=rule.id, triggered_at=T1))
    inc = await repo.create(_incident(rule_id=rule.id, triggered_at=T2))
    await repo.resolve_incident(inc.id, resolved_at=T2)

    result = await repo.list_all()
    assert len(result) == 3


@pytest.mark.asyncio
async def test_list_all_filter_by_status(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    inc1 = await repo.create(_incident(rule_id=rule.id, triggered_at=T0))
    await repo.create(_incident(rule_id=rule.id, triggered_at=T1))
    await repo.resolve_incident(inc1.id, resolved_at=T1)

    open_only = await repo.list_all(status=IncidentStatus.OPEN)
    resolved_only = await repo.list_all(status=IncidentStatus.RESOLVED)

    assert len(open_only) == 1
    assert open_only[0].status == IncidentStatus.OPEN
    assert len(resolved_only) == 1
    assert resolved_only[0].status == IncidentStatus.RESOLVED


@pytest.mark.asyncio
async def test_list_all_filter_by_server_id(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    await repo.create(_incident(rule_id=rule.id, server_id=1, triggered_at=T0))
    await repo.create(_incident(rule_id=rule.id, server_id=1, triggered_at=T1))
    await repo.create(_incident(rule_id=rule.id, server_id=2, triggered_at=T0))

    result = await repo.list_all(server_id=1)

    assert len(result) == 2
    assert all(i.server_id == 1 for i in result)


@pytest.mark.asyncio
async def test_list_all_ordered_most_recent_first(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    await repo.create(_incident(rule_id=rule.id, triggered_at=T0))
    await repo.create(_incident(rule_id=rule.id, triggered_at=T2))
    await repo.create(_incident(rule_id=rule.id, triggered_at=T1))

    result = await repo.list_all()

    assert result[0].triggered_at == T2
    assert result[1].triggered_at == T1
    assert result[2].triggered_at == T0


@pytest.mark.asyncio
async def test_list_all_limit_and_offset(session):
    rule = await AlertRuleRepository(session).create(_rule())
    repo = IncidentRepository(session)

    for hour in range(5):
        await repo.create(_incident(
            rule_id=rule.id,
            triggered_at=datetime(2024, 1, 15, hour, 0, 0),
        ))

    page1 = await repo.list_all(limit=2, offset=0)
    page2 = await repo.list_all(limit=2, offset=2)

    assert len(page1) == 2
    assert len(page2) == 2
    assert {i.id for i in page1}.isdisjoint({i.id for i in page2})
