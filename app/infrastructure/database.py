import os
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker
)
from sqlalchemy.orm import DeclarativeBase
from motor.motor_asyncio import AsyncIOMotorClient

# PostgreSQL setup
DEFAULT_PG_URL = (
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5434/infraguard"
)
POSTGRES_URL = os.getenv("DATABASE_URL", DEFAULT_PG_URL)
engine = create_async_engine(
    POSTGRES_URL,
    echo=True,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=5,
    max_overflow=10,
)
AsyncSessionLocal = async_sessionmaker(
    bind=engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


# MongoDB setup
MONGO_URL = os.getenv("MONGO_URL", "mongodb://admin:admin@127.0.0.1:27017")
mongo_client = AsyncIOMotorClient(MONGO_URL)
mongo_db = mongo_client["infraguard"]


def get_mongo_db():
    return mongo_db
