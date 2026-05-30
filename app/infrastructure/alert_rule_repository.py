from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import AlertRuleCreate
from app.infrastructure.orm_models import AlertRuleORM


class AlertRuleRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: AlertRuleCreate) -> AlertRuleORM:
        rule = AlertRuleORM(**data.model_dump())
        self._session.add(rule)
        await self._session.commit()
        await self._session.refresh(rule)
        return rule

    async def get_by_id(self, rule_id: int) -> Optional[AlertRuleORM]:
        result = await self._session.execute(
            select(AlertRuleORM).where(AlertRuleORM.id == rule_id)
        )
        return result.scalar_one_or_none()

    async def list_enabled(self) -> list[AlertRuleORM]:
        result = await self._session.execute(
            select(AlertRuleORM).where(AlertRuleORM.enabled.is_(True))
        )
        return list(result.scalars().all())

    async def list_all(
        self, server_id: Optional[int] = None
    ) -> list[AlertRuleORM]:
        q = select(AlertRuleORM)
        if server_id is not None:
            q = q.where(AlertRuleORM.server_id == server_id)
        result = await self._session.execute(q)
        return list(result.scalars().all())

    async def delete(self, rule_id: int) -> bool:
        rule = await self.get_by_id(rule_id)
        if rule is None:
            return False
        await self._session.delete(rule)
        await self._session.commit()
        return True
