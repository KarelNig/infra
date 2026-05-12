from datetime import datetime
from pydantic import BaseModel, Field


class ServerBase(BaseModel):
    name: str
    provider: str
    size: str
    status: str


class ServerCreate(ServerBase):
    pass


class ServerResponse(ServerBase):
    id: int

    class Config:
        from_attributes = True


class MetricCreate(BaseModel):
    server_id: int
    cpu_usage: float = Field(..., ge=0, le=100)
    memory_usage: float = Field(..., ge=0, le=100)
    timestamp: datetime
