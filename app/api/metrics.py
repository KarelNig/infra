from fastapi import APIRouter, Depends, Query

from app.api.dependencies import get_metric_repository
from app.domain.models import MetricCreate, RollupResponse, TimeWindow
from app.infrastructure.metric_repository import MetricRepository
from app.services.websocket_manager import manager

router = APIRouter(prefix="/metrics", tags=["metrics"])

_BUCKET_MINUTES: dict[TimeWindow, int] = {
    TimeWindow.H1:  1,
    TimeWindow.H24: 60,
    TimeWindow.D7:  1440,
}


@router.post("/", status_code=201)
async def save_metric(
    data: MetricCreate,
    repo: MetricRepository = Depends(get_metric_repository),
) -> dict[str, str]:
    await repo.save(data)
    await manager.broadcast_to_server(data.server_id, data.model_dump(mode="json"))
    return {"status": "saved"}


@router.get("/{server_id}/avg-cpu")
async def get_avg_cpu(
    server_id: int,
    repo: MetricRepository = Depends(get_metric_repository),
) -> dict[str, float | None]:
    avg = await repo.get_average_cpu(server_id)
    return {"server_id": server_id, "avg_cpu_last_5min": avg}


@router.get("/{server_id}/rollup", response_model=RollupResponse)
async def get_rollup(
    server_id: int,
    window: TimeWindow = Query(default=TimeWindow.H1),
    repo: MetricRepository = Depends(get_metric_repository),
) -> RollupResponse:
    data = await repo.get_rollup(server_id=server_id, window=window)
    return RollupResponse(
        server_id=server_id,
        window=window,
        bucket_size_minutes=_BUCKET_MINUTES[window],
        data=data,
    )
