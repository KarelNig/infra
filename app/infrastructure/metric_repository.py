from datetime import datetime, timedelta, timezone
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorDatabase

from app.domain.models import MetricBucket, MetricCreate, TimeWindow

# Maps each TimeWindow to:
#   delta      — how far back to look
#   date_fmt   — MongoDB $dateToString format (used for grouping and parsing back)
_WINDOW_CFG: dict[TimeWindow, dict] = {
    TimeWindow.H1:  {"delta": timedelta(hours=1),  "date_fmt": "%Y-%m-%dT%H:%M"},
    TimeWindow.H24: {"delta": timedelta(hours=24), "date_fmt": "%Y-%m-%dT%H"},
    TimeWindow.D7:  {"delta": timedelta(days=7),   "date_fmt": "%Y-%m-%d"},
}


class MetricRepository:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._collection = db["metrics"]

    async def save(self, metric: MetricCreate) -> None:
        await self._collection.insert_one(metric.model_dump())

    async def get_average_cpu(self, server_id: int) -> Optional[float]:
        since = datetime.now(tz=timezone.utc) - timedelta(minutes=5)
        pipeline = [
            {
                "$match": {
                    "server_id": server_id,
                    "timestamp": {"$gte": since},
                }
            },
            {
                "$group": {
                    "_id": "$server_id",
                    "avg_cpu": {"$avg": "$cpu_usage"},
                }
            },
        ]
        async for doc in self._collection.aggregate(pipeline):
            return float(doc["avg_cpu"])
        return None

    async def get_metric_avg(
        self, server_id: int, metric: str, window_minutes: int
    ) -> Optional[float]:
        since = datetime.now(tz=timezone.utc) - timedelta(minutes=window_minutes)
        pipeline = [
            {"$match": {"server_id": server_id, "timestamp": {"$gte": since}}},
            {"$group": {"_id": None, "avg": {"$avg": f"${metric}"}}},
        ]
        async for doc in self._collection.aggregate(pipeline):
            return round(float(doc["avg"]), 2)
        return None

    async def get_rollup(
        self, server_id: int, window: TimeWindow
    ) -> list[MetricBucket]:
        cfg = _WINDOW_CFG[window]
        since = datetime.now(tz=timezone.utc) - cfg["delta"]
        date_fmt: str = cfg["date_fmt"]

        pipeline = [
            {
                "$match": {
                    "server_id": server_id,
                    "timestamp": {"$gte": since},
                }
            },
            {
                "$group": {
                    "_id": {
                        "$dateToString": {"format": date_fmt, "date": "$timestamp"}
                    },
                    "avg_cpu":    {"$avg": "$cpu_usage"},
                    "avg_memory": {"$avg": "$memory_usage"},
                    "max_cpu":    {"$max": "$cpu_usage"},
                    "max_memory": {"$max": "$memory_usage"},
                }
            },
            {"$sort": {"_id": 1}},
        ]

        buckets: list[MetricBucket] = []
        async for doc in self._collection.aggregate(pipeline):
            buckets.append(
                MetricBucket(
                    timestamp=datetime.strptime(doc["_id"], date_fmt).replace(
                        tzinfo=timezone.utc
                    ),
                    avg_cpu=round(doc["avg_cpu"], 2),
                    avg_memory=round(doc["avg_memory"], 2),
                    max_cpu=round(doc["max_cpu"], 2),
                    max_memory=round(doc["max_memory"], 2),
                )
            )
        return buckets
