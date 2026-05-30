from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ServerBase(BaseModel):
    name: str
    provider: str
    size: str
    status: str


class ServerCreate(ServerBase):
    pass


class ServerResponse(ServerBase):
    id: int

    model_config = ConfigDict(from_attributes=True)


class MetricCreate(BaseModel):
    server_id: int
    cpu_usage: float = Field(..., ge=0, le=100)
    memory_usage: float = Field(..., ge=0, le=100)
    timestamp: datetime


class TimeWindow(StrEnum):
    H1 = "1h"
    H24 = "24h"
    D7 = "7d"


# ---------------------------------------------------------------------------
# Alert / Incident domain
# ---------------------------------------------------------------------------

class AlertMetric(StrEnum):
    CPU    = "cpu_usage"
    MEMORY = "memory_usage"


class AlertOperator(StrEnum):
    GT  = ">"
    GTE = ">="
    LT  = "<"
    LTE = "<="


class AlertSeverity(StrEnum):
    WARNING  = "warning"
    CRITICAL = "critical"


class IncidentStatus(StrEnum):
    OPEN         = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED     = "resolved"


class AlertRuleCreate(BaseModel):
    server_id: int
    metric: AlertMetric
    threshold_pct: float = Field(..., ge=0, le=100)
    operator: AlertOperator
    window_minutes: int = Field(default=5, ge=1, le=1440)
    severity: AlertSeverity
    enabled: bool = True


class AlertRuleResponse(AlertRuleCreate):
    id: int

    model_config = ConfigDict(from_attributes=True)


class IncidentCreate(BaseModel):
    server_id: int
    rule_id: int
    message: str
    severity: AlertSeverity
    triggered_at: datetime


class IncidentResponse(IncidentCreate):
    id: int
    status: IncidentStatus
    resolved_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class MetricBucket(BaseModel):
    timestamp: datetime
    avg_cpu: float
    avg_memory: float
    max_cpu: float
    max_memory: float


class RollupResponse(BaseModel):
    server_id: int
    window: TimeWindow
    bucket_size_minutes: int
    data: list[MetricBucket]
