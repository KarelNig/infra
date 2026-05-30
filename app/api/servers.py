from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_server_repository
from app.domain.models import ServerCreate, ServerResponse
from app.infrastructure.server_repository import ServerRepository

router = APIRouter(prefix="/servers", tags=["servers"])


@router.post("/", response_model=ServerResponse, status_code=201)
async def create_server(
    data: ServerCreate,
    repo: ServerRepository = Depends(get_server_repository),
) -> ServerResponse:
    server = await repo.create(data)
    return ServerResponse.model_validate(server)


@router.get("/", response_model=list[ServerResponse])
async def list_servers(
    repo: ServerRepository = Depends(get_server_repository),
) -> list[ServerResponse]:
    servers = await repo.list_all()
    return [ServerResponse.model_validate(s) for s in servers]


@router.get("/{server_id}", response_model=ServerResponse)
async def get_server(
    server_id: int,
    repo: ServerRepository = Depends(get_server_repository),
) -> ServerResponse:
    server = await repo.get_by_id(server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Server not found")
    return ServerResponse.model_validate(server)
