import logging
import operator as _op
from datetime import datetime, timezone

from app.domain.models import AlertSeverity, IncidentCreate
from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.metric_repository import MetricRepository

logger = logging.getLogger(__name__)

_OPERATORS = {
    ">":  _op.gt,
    ">=": _op.ge,
    "<":  _op.lt,
    "<=": _op.le,
}


class AlertingService:
    def __init__(
        self,
        rule_repo: AlertRuleRepository,
        incident_repo: IncidentRepository,
        metric_repo: MetricRepository,
    ) -> None:
        self._rule_repo = rule_repo
        self._incident_repo = incident_repo
        self._metric_repo = metric_repo

    async def check_rules(self) -> None:
        rules = await self._rule_repo.list_enabled()
        for rule in rules:
            try:
                await self._evaluate_rule(rule)
            except Exception as exc:
                logger.warning(
                    "Failed to evaluate rule %s (server %s): %s",
                    rule.id, rule.server_id, exc,
                )

    async def _evaluate_rule(self, rule) -> None:
        avg = await self._metric_repo.get_metric_avg(
            server_id=rule.server_id,
            metric=rule.metric,
            window_minutes=rule.window_minutes,
        )
        if avg is None:
            return

        exceeded = _OPERATORS[rule.operator](avg, rule.threshold_pct)
        open_incident = await self._incident_repo.get_open_for_rule(
            server_id=rule.server_id, rule_id=rule.id
        )

        if exceeded and open_incident is None:
            await self._incident_repo.create(
                IncidentCreate(
                    server_id=rule.server_id,
                    rule_id=rule.id,
                    message=(
                        f"{rule.metric} {rule.operator} {rule.threshold_pct}% "
                        f"(current: {avg:.1f}%)"
                    ),
                    severity=AlertSeverity(rule.severity),
                    triggered_at=datetime.now(tz=timezone.utc),
                )
            )
        elif not exceeded and open_incident is not None:
            await self._incident_repo.resolve_incident(
                incident_id=open_incident.id,
                resolved_at=datetime.now(tz=timezone.utc),
            )
