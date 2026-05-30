import asyncio
import logging
import os

from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.database import AsyncSessionLocal, get_mongo_db
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.metric_repository import MetricRepository
from app.services.alerting_service import AlertingService

logger = logging.getLogger(__name__)

ALERT_EVAL_INTERVAL: int = int(os.getenv("ALERT_EVAL_INTERVAL", "30"))


async def alerting_worker_loop() -> None:
    logger.info("Alerting worker started (interval=%ds)", ALERT_EVAL_INTERVAL)
    try:
        while True:
            try:
                async with AsyncSessionLocal() as session:
                    service = AlertingService(
                        rule_repo=AlertRuleRepository(session),
                        incident_repo=IncidentRepository(session),
                        metric_repo=MetricRepository(get_mongo_db()),
                    )
                    await service.check_rules()
            except Exception as exc:
                logger.warning("Alert evaluation cycle failed: %s", exc)
            await asyncio.sleep(ALERT_EVAL_INTERVAL)
    except asyncio.CancelledError:
        logger.info("Alerting worker stopped")
