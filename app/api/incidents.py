from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_incident_repository
from app.domain.models import IncidentResponse, IncidentStatus
from app.infrastructure.incident_repository import IncidentRepository

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("/", response_model=list[IncidentResponse])
async def list_incidents(
    status: Optional[IncidentStatus] = None,
    server_id: Optional[int] = None,
    limit: int = 100,
    offset: int = 0,
    repo: IncidentRepository = Depends(get_incident_repository),
) -> list[IncidentResponse]:
    incidents = await repo.list_all(status=status, server_id=server_id, limit=limit, offset=offset)
    return [IncidentResponse.model_validate(i) for i in incidents]


@router.post("/{incident_id}/acknowledge", response_model=IncidentResponse)
async def acknowledge_incident(
    incident_id: int,
    repo: IncidentRepository = Depends(get_incident_repository),
) -> IncidentResponse:
    incident = await repo.acknowledge_incident(incident_id)
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found")
    return IncidentResponse.model_validate(incident)
