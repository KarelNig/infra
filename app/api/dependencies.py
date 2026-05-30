from fastapi import Depends
from motor.motor_asyncio import AsyncIOMotorDatabase
from sqlalchemy.ext.asyncio import AsyncSession

from app.infrastructure.alert_rule_repository import AlertRuleRepository
from app.infrastructure.database import get_db, get_mongo_db
from app.infrastructure.incident_repository import IncidentRepository
from app.infrastructure.metric_repository import MetricRepository
from app.infrastructure.server_repository import ServerRepository
from app.services.terraform_service import TerraformService


def get_server_repository(
    session: AsyncSession = Depends(get_db),
) -> ServerRepository:
    return ServerRepository(session)


def get_metric_repository(
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
) -> MetricRepository:
    return MetricRepository(db)


def get_terraform_service() -> TerraformService:
    return TerraformService()


def get_alert_rule_repository(
    session: AsyncSession = Depends(get_db),
) -> AlertRuleRepository:
    return AlertRuleRepository(session)


def get_incident_repository(
    session: AsyncSession = Depends(get_db),
) -> IncidentRepository:
    return IncidentRepository(session)
