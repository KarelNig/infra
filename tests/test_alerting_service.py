"""
TDD suite for Stage 3: AlertingService.check_rules() logic.

All three repositories are mocked — no DB connections needed.
ORM objects are instantiated directly as transient Python objects.
"""
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.domain.models import AlertSeverity
from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.metric_repository import MetricRepository
from app.infrastructure.orm_models import AlertRuleORM, IncidentORM
from app.services.alerting_service import AlertingService


# ---------------------------------------------------------------------------
# Helpers: build transient ORM objects without a DB session
# ---------------------------------------------------------------------------

def _rule(
    id: int = 1,
    server_id: int = 1,
    metric: str = "cpu_usage",
    threshold_pct: float = 85.0,
    operator: str = ">",
    window_minutes: int = 5,
    severity: str = "critical",
) -> AlertRuleORM:
    return AlertRuleORM(
        id=id, server_id=server_id, metric=metric,
        threshold_pct=threshold_pct, operator=operator,
        window_minutes=window_minutes, severity=severity, enabled=True,
    )


def _open_incident(id: int = 100, server_id: int = 1, rule_id: int = 1) -> IncidentORM:
    return IncidentORM(
        id=id, server_id=server_id, rule_id=rule_id,
        message="prev", severity="critical", status="open",
        triggered_at=datetime(2024, 1, 15, 10, 0, 0),
    )


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def rule_repo() -> MagicMock:
    repo = MagicMock(spec=AlertRuleRepository)
    repo.list_enabled = AsyncMock(return_value=[])
    return repo


@pytest.fixture
def incident_repo() -> MagicMock:
    repo = MagicMock(spec=IncidentRepository)
    repo.get_open_for_rule = AsyncMock(return_value=None)
    repo.create = AsyncMock()
    repo.resolve_incident = AsyncMock()
    return repo


@pytest.fixture
def metric_repo() -> MagicMock:
    repo = MagicMock(spec=MetricRepository)
    repo.get_metric_avg = AsyncMock(return_value=None)
    return repo


@pytest.fixture
def service(rule_repo, incident_repo, metric_repo) -> AlertingService:
    return AlertingService(
        rule_repo=rule_repo,
        incident_repo=incident_repo,
        metric_repo=metric_repo,
    )


# ===========================================================================
# Core scenarios
# ===========================================================================

@pytest.mark.asyncio
async def test_no_enabled_rules_nothing_happens(service, rule_repo, metric_repo, incident_repo):
    rule_repo.list_enabled.return_value = []

    await service.check_rules()

    metric_repo.get_metric_avg.assert_not_awaited()
    incident_repo.create.assert_not_awaited()
    incident_repo.resolve_incident.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_metric_data_skips_rule(service, rule_repo, incident_repo, metric_repo):
    rule_repo.list_enabled.return_value = [_rule()]
    metric_repo.get_metric_avg.return_value = None

    await service.check_rules()

    incident_repo.create.assert_not_awaited()
    incident_repo.resolve_incident.assert_not_awaited()


@pytest.mark.asyncio
async def test_threshold_exceeded_creates_incident(service, rule_repo, incident_repo, metric_repo):
    rule_repo.list_enabled.return_value = [_rule(threshold_pct=85.0, operator=">")]
    metric_repo.get_metric_avg.return_value = 91.0
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()

    incident_repo.create.assert_awaited_once()
    created = incident_repo.create.call_args.args[0]
    assert created.server_id == 1
    assert created.rule_id == 1
    assert created.severity == AlertSeverity.CRITICAL


@pytest.mark.asyncio
async def test_deduplication_no_second_incident_when_one_already_open(
    service, rule_repo, incident_repo, metric_repo
):
    rule_repo.list_enabled.return_value = [_rule(threshold_pct=85.0, operator=">")]
    metric_repo.get_metric_avg.return_value = 91.0
    incident_repo.get_open_for_rule.return_value = _open_incident()

    await service.check_rules()

    incident_repo.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_metric_normalized_resolves_open_incident(
    service, rule_repo, incident_repo, metric_repo
):
    rule_repo.list_enabled.return_value = [_rule(threshold_pct=85.0, operator=">")]
    metric_repo.get_metric_avg.return_value = 60.0
    open_inc = _open_incident(id=42)
    incident_repo.get_open_for_rule.return_value = open_inc

    await service.check_rules()

    incident_repo.resolve_incident.assert_awaited_once()
    resolved_id = (
        incident_repo.resolve_incident.call_args.kwargs.get("incident_id")
        or incident_repo.resolve_incident.call_args.args[0]
    )
    assert resolved_id == 42


@pytest.mark.asyncio
async def test_metric_normal_no_open_incident_does_nothing(
    service, rule_repo, incident_repo, metric_repo
):
    rule_repo.list_enabled.return_value = [_rule(threshold_pct=85.0, operator=">")]
    metric_repo.get_metric_avg.return_value = 50.0
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()

    incident_repo.create.assert_not_awaited()
    incident_repo.resolve_incident.assert_not_awaited()


# ===========================================================================
# Operator variations (parametrized)
# ===========================================================================

@pytest.mark.asyncio
@pytest.mark.parametrize("operator,avg,threshold,should_fire", [
    (">",  90.0, 85.0, True),
    (">",  85.0, 85.0, False),
    (">",  80.0, 85.0, False),
    (">=", 85.0, 85.0, True),
    (">=", 84.9, 85.0, False),
    ("<",  20.0, 30.0, True),
    ("<",  30.0, 30.0, False),
    ("<=", 30.0, 30.0, True),
    ("<=", 30.1, 30.0, False),
])
async def test_operator_evaluation(
    operator, avg, threshold, should_fire,
    service, rule_repo, incident_repo, metric_repo,
):
    rule_repo.list_enabled.return_value = [
        _rule(threshold_pct=threshold, operator=operator)
    ]
    metric_repo.get_metric_avg.return_value = avg
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()

    if should_fire:
        incident_repo.create.assert_awaited_once()
    else:
        incident_repo.create.assert_not_awaited()


# ===========================================================================
# Multi-rule and resilience
# ===========================================================================

@pytest.mark.asyncio
async def test_all_enabled_rules_are_evaluated(service, rule_repo, incident_repo, metric_repo):
    rule_repo.list_enabled.return_value = [
        _rule(id=1, server_id=1),
        _rule(id=2, server_id=2),
        _rule(id=3, server_id=3),
    ]
    metric_repo.get_metric_avg.return_value = 90.0
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()

    assert incident_repo.create.await_count == 3


@pytest.mark.asyncio
async def test_continues_after_individual_rule_failure(
    service, rule_repo, incident_repo, metric_repo
):
    """One failing rule must not abort evaluation of subsequent rules."""
    rule_repo.list_enabled.return_value = [_rule(id=1), _rule(id=2)]
    metric_repo.get_metric_avg.side_effect = [Exception("mongo error"), 90.0]
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()  # must not raise

    incident_repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_metric_avg_called_with_rule_parameters(service, rule_repo, metric_repo):
    rule = _rule(server_id=5, metric="memory_usage", window_minutes=10)
    rule_repo.list_enabled.return_value = [rule]
    metric_repo.get_metric_avg.return_value = None

    await service.check_rules()

    metric_repo.get_metric_avg.assert_awaited_once_with(
        server_id=5, metric="memory_usage", window_minutes=10
    )


@pytest.mark.asyncio
async def test_incident_message_contains_metric_and_current_value(
    service, rule_repo, incident_repo, metric_repo,
):
    rule_repo.list_enabled.return_value = [
        _rule(metric="cpu_usage", threshold_pct=85.0, operator=">")
    ]
    metric_repo.get_metric_avg.return_value = 92.5
    incident_repo.get_open_for_rule.return_value = None

    await service.check_rules()

    msg = incident_repo.create.call_args.args[0].message
    assert "cpu_usage" in msg
    assert "92.5" in msg
