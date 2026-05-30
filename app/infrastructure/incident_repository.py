from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import IncidentCreate, IncidentStatus
from app.infrastructure.orm_models import IncidentORM


class IncidentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: IncidentCreate) -> IncidentORM:
        incident = IncidentORM(**data.model_dump(), status=IncidentStatus.OPEN)
        self._session.add(incident)
        await self._session.commit()
        await self._session.refresh(incident)
        return incident

    async def get_by_id(self, incident_id: int) -> Optional[IncidentORM]:
        result = await self._session.execute(
            select(IncidentORM).where(IncidentORM.id == incident_id)
        )
        return result.scalar_one_or_none()

    async def get_open_for_rule(
        self, server_id: int, rule_id: int
    ) -> Optional[IncidentORM]:
        """Returns the single open incident for a server+rule pair, or None."""
        result = await self._session.execute(
            select(IncidentORM).where(
                IncidentORM.server_id == server_id,
                IncidentORM.rule_id == rule_id,
                IncidentORM.status == IncidentStatus.OPEN,
            )
        )
        return result.scalar_one_or_none()

    async def get_open_incidents_for_server(
        self, server_id: int
    ) -> list[IncidentORM]:
        result = await self._session.execute(
            select(IncidentORM).where(
                IncidentORM.server_id == server_id,
                IncidentORM.status == IncidentStatus.OPEN,
            )
        )
        return list(result.scalars().all())

    async def resolve_incident(
        self, incident_id: int, resolved_at: datetime
    ) -> Optional[IncidentORM]:
        incident = await self.get_by_id(incident_id)
        if incident is None:
            return None
        incident.status = IncidentStatus.RESOLVED
        incident.resolved_at = resolved_at
        await self._session.commit()
        await self._session.refresh(incident)
        return incident

    async def acknowledge_incident(
        self, incident_id: int
    ) -> Optional[IncidentORM]:
        incident = await self.get_by_id(incident_id)
        if incident is None:
            return None
        incident.status = IncidentStatus.ACKNOWLEDGED
        await self._session.commit()
        await self._session.refresh(incident)
        return incident

    async def list_all(
        self,
        status: Optional[IncidentStatus] = None,
        server_id: Optional[int] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[IncidentORM]:
        q = select(IncidentORM).order_by(IncidentORM.triggered_at.desc())
        if status is not None:
            q = q.where(IncidentORM.status == status)
        if server_id is not None:
            q = q.where(IncidentORM.server_id == server_id)
        q = q.limit(limit).offset(offset)
        result = await self._session.execute(q)
        return list(result.scalars().all())
