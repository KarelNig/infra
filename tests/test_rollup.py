"""
TDD suite for Stage 1: MongoDB Rollup aggregations + API endpoints.

Isolation strategy
------------------
* Repository unit tests: MetricRepository is instantiated with a hand-rolled
  _AsyncCursor mock — no Motor / MongoDB process needed.
* Endpoint tests: a minimal FastAPI app (_app) includes only the metrics
  router, has NO lifespan, and uses dependency_overrides to inject a
  MagicMock repository.  This avoids any PostgreSQL / MongoDB connection.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_metric_repository
from app.api.metrics import router as metrics_router
from app.domain.models import MetricBucket, TimeWindow
from app.infrastructure.metric_repository import MetricRepository


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _AsyncCursor:
    """Minimal async-iterable mimicking Motor's AggregateCursor."""

    def __init__(self, docs: list) -> None:
        self._docs = docs
        self._index = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._index >= len(self._docs):
            raise StopAsyncIteration
        doc = self._docs[self._index]
        self._index += 1
        return doc


def _make_repo(docs: list) -> MetricRepository:
    """MetricRepository backed by a mocked Motor collection."""
    collection = MagicMock()
    collection.aggregate = MagicMock(return_value=_AsyncCursor(docs))
    db = MagicMock()
    db.__getitem__ = MagicMock(return_value=collection)
    return MetricRepository(db)


# ---------------------------------------------------------------------------
# Minimal test app — no lifespan, no real DB connections
# ---------------------------------------------------------------------------

_app = FastAPI()
_app.include_router(metrics_router)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def override():
    """Sets a mock MetricRepository on _app; clears after the test."""
    def _set(repo: MetricRepository) -> None:
        _app.dependency_overrides[get_metric_repository] = lambda: repo

    yield _set
    _app.dependency_overrides.clear()


# ===========================================================================
# MetricRepository.get_rollup — unit tests
# ===========================================================================

@pytest.mark.asyncio
async def test_get_rollup_1h_returns_metric_buckets():
    docs = [
        {"_id": "2024-01-15T10:00", "avg_cpu": 45.5, "avg_memory": 60.3,
         "max_cpu": 80.0, "max_memory": 90.0},
        {"_id": "2024-01-15T10:01", "avg_cpu": 50.25, "avg_memory": 65.7,
         "max_cpu": 85.0, "max_memory": 95.0},
    ]
    result = await _make_repo(docs).get_rollup(server_id=1, window=TimeWindow.H1)

    assert len(result) == 2
    assert isinstance(result[0], MetricBucket)
    assert result[0].avg_cpu == 45.5
    assert result[0].avg_memory == 60.3
    assert result[0].max_cpu == 80.0
    assert result[0].timestamp == datetime(2024, 1, 15, 10, 0, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_get_rollup_24h_parses_hour_format():
    docs = [
        {"_id": "2024-01-15T08", "avg_cpu": 30.0, "avg_memory": 50.0,
         "max_cpu": 60.0, "max_memory": 70.0},
        {"_id": "2024-01-15T09", "avg_cpu": 40.0, "avg_memory": 55.0,
         "max_cpu": 65.0, "max_memory": 75.0},
    ]
    result = await _make_repo(docs).get_rollup(server_id=2, window=TimeWindow.H24)

    assert len(result) == 2
    assert result[0].timestamp == datetime(2024, 1, 15, 8, 0, tzinfo=timezone.utc)
    assert result[1].timestamp == datetime(2024, 1, 15, 9, 0, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_get_rollup_7d_parses_day_format():
    docs = [
        {"_id": "2024-01-13", "avg_cpu": 20.0, "avg_memory": 40.0,
         "max_cpu": 50.0, "max_memory": 60.0},
        {"_id": "2024-01-14", "avg_cpu": 25.0, "avg_memory": 45.0,
         "max_cpu": 55.0, "max_memory": 65.0},
        {"_id": "2024-01-15", "avg_cpu": 30.0, "avg_memory": 50.0,
         "max_cpu": 60.0, "max_memory": 70.0},
    ]
    result = await _make_repo(docs).get_rollup(server_id=3, window=TimeWindow.D7)

    assert len(result) == 3
    assert result[0].timestamp == datetime(2024, 1, 13, tzinfo=timezone.utc)
    assert result[2].timestamp == datetime(2024, 1, 15, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_get_rollup_empty_returns_empty_list():
    result = await _make_repo([]).get_rollup(server_id=99, window=TimeWindow.H1)
    assert result == []


@pytest.mark.asyncio
async def test_get_rollup_rounds_values_to_two_decimal_places():
    docs = [
        {"_id": "2024-01-15T10:00", "avg_cpu": 33.3333, "avg_memory": 66.6666,
         "max_cpu": 77.7777, "max_memory": 88.8888},
    ]
    result = await _make_repo(docs).get_rollup(server_id=1, window=TimeWindow.H1)

    assert result[0].avg_cpu == 33.33
    assert result[0].avg_memory == 66.67
    assert result[0].max_cpu == 77.78
    assert result[0].max_memory == 88.89


@pytest.mark.asyncio
async def test_get_rollup_passes_correct_server_id_in_match():
    """$match stage must filter by the exact server_id passed."""
    collection = MagicMock()
    collection.aggregate = MagicMock(return_value=_AsyncCursor([]))
    db = MagicMock()
    db.__getitem__ = MagicMock(return_value=collection)
    repo = MetricRepository(db)

    await repo.get_rollup(server_id=42, window=TimeWindow.H1)

    pipeline = collection.aggregate.call_args.args[0]
    assert pipeline[0]["$match"]["server_id"] == 42


@pytest.mark.asyncio
async def test_get_rollup_pipeline_ends_with_ascending_sort():
    """Last stage must sort ascending so graph data is time-ordered."""
    collection = MagicMock()
    collection.aggregate = MagicMock(return_value=_AsyncCursor([]))
    db = MagicMock()
    db.__getitem__ = MagicMock(return_value=collection)
    repo = MetricRepository(db)

    await repo.get_rollup(server_id=1, window=TimeWindow.H24)

    pipeline = collection.aggregate.call_args.args[0]
    assert pipeline[-1] == {"$sort": {"_id": 1}}


# ===========================================================================
# GET /metrics/{server_id}/rollup — API endpoint tests
# ===========================================================================

@pytest.mark.asyncio
async def test_rollup_endpoint_default_window_is_1h(override):
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=[])
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        response = await client.get("/metrics/1/rollup")

    assert response.status_code == 200
    mock_repo.get_rollup.assert_awaited_once_with(
        server_id=1, window=TimeWindow.H1
    )


@pytest.mark.asyncio
async def test_rollup_endpoint_full_response_shape(override):
    buckets = [
        MetricBucket(
            timestamp=datetime(2024, 1, 15, 10, 0, tzinfo=timezone.utc),
            avg_cpu=45.0, avg_memory=60.0,
            max_cpu=80.0, max_memory=90.0,
        )
    ]
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=buckets)
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        response = await client.get("/metrics/5/rollup?window=1h")

    assert response.status_code == 200
    body = response.json()
    assert body["server_id"] == 5
    assert body["window"] == "1h"
    assert body["bucket_size_minutes"] == 1
    assert len(body["data"]) == 1
    assert body["data"][0]["avg_cpu"] == 45.0
    assert body["data"][0]["max_memory"] == 90.0


@pytest.mark.asyncio
@pytest.mark.parametrize("window,expected_bucket_minutes", [
    ("1h",   1),
    ("24h",  60),
    ("7d",   1440),
])
async def test_rollup_endpoint_bucket_size_matches_window(
    window, expected_bucket_minutes, override
):
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=[])
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        response = await client.get(f"/metrics/1/rollup?window={window}")

    assert response.status_code == 200
    assert response.json()["bucket_size_minutes"] == expected_bucket_minutes


@pytest.mark.asyncio
async def test_rollup_endpoint_empty_data_array(override):
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=[])
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        response = await client.get("/metrics/1/rollup?window=7d")

    assert response.status_code == 200
    assert response.json()["data"] == []


@pytest.mark.asyncio
async def test_rollup_endpoint_invalid_window_returns_422(override):
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=[])
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        response = await client.get("/metrics/1/rollup?window=2h")

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_rollup_endpoint_calls_repo_with_correct_window(override):
    mock_repo = MagicMock(spec=MetricRepository)
    mock_repo.get_rollup = AsyncMock(return_value=[])
    override(mock_repo)

    async with AsyncClient(
        transport=ASGITransport(app=_app), base_url="http://test"
    ) as client:
        await client.get("/metrics/7/rollup?window=24h")

    mock_repo.get_rollup.assert_awaited_once_with(
        server_id=7, window=TimeWindow.H24
    )


# ===========================================================================
# MetricRepository.get_metric_avg — unit tests
# ===========================================================================

@pytest.mark.asyncio
async def test_get_metric_avg_returns_rounded_average():
    docs = [{"avg": 75.5555}]
    result = await _make_repo(docs).get_metric_avg(
        server_id=1, metric="cpu_usage", window_minutes=5
    )
    assert result == 75.56


@pytest.mark.asyncio
async def test_get_metric_avg_returns_none_when_no_data():
    result = await _make_repo([]).get_metric_avg(
        server_id=99, metric="cpu_usage", window_minutes=5
    )
    assert result is None


@pytest.mark.asyncio
async def test_get_metric_avg_passes_correct_server_id_and_metric():
    collection = MagicMock()
    collection.aggregate = MagicMock(return_value=_AsyncCursor([]))
    db = MagicMock()
    db.__getitem__ = MagicMock(return_value=collection)
    repo = MetricRepository(db)

    await repo.get_metric_avg(server_id=7, metric="memory_usage", window_minutes=10)

    pipeline = collection.aggregate.call_args.args[0]
    assert pipeline[0]["$match"]["server_id"] == 7
    assert pipeline[1]["$group"]["avg"] == {"$avg": "$memory_usage"}
