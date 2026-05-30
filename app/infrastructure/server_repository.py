from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import ServerCreate
from app.infrastructure.orm_models import ServerORM


class ServerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, data: ServerCreate) -> ServerORM:
        server = ServerORM(**data.model_dump())
        self._session.add(server)
        await self._session.commit()
        await self._session.refresh(server)
        return server

    async def get_by_id(self, server_id: int) -> Optional[ServerORM]:
        result = await self._session.execute(
            select(ServerORM).where(ServerORM.id == server_id)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[ServerORM]:
        result = await self._session.execute(select(ServerORM))
        return list(result.scalars().all())
