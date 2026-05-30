import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

from app.api.alerts import router as alerts_router
from app.api.incidents import router as incidents_router
from app.api.metrics import router as metrics_router
from app.api.servers import router as servers_router
from app.api.ws import router as ws_router
from app.infrastructure.database import Base, engine, mongo_db
from app.workers.alert_worker import alerting_worker_loop
import app.infrastructure.orm_models  # noqa: F401 — registers ORM models with Base.metadata


@asynccontextmanager
async def lifespan(app: FastAPI):
    for attempt in range(1, 6):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            break
        except Exception as exc:
            if attempt == 5:
                raise RuntimeError(f"PostgreSQL unreachable after 5 attempts: {exc}") from exc
            wait = attempt * 2
            logger.warning("DB not ready (attempt %d/5): %s — retrying in %ds", attempt, exc, wait)
            await engine.dispose()
            await asyncio.sleep(wait)

    coll = mongo_db["metrics"]
    await coll.create_index([("server_id", 1), ("timestamp", -1)])
    await coll.create_index("timestamp", expireAfterSeconds=7 * 24 * 3600)

    worker = asyncio.create_task(alerting_worker_loop())
    yield
    worker.cancel()
    try:
        await worker
    except asyncio.CancelledError:
        pass


app = FastAPI(title="InfraGuard API", lifespan=lifespan)
app.include_router(servers_router)
app.include_router(metrics_router)
app.include_router(alerts_router)
app.include_router(incidents_router)
app.include_router(ws_router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "InfraGuard API is running"}
