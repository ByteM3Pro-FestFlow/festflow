from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from festflow import config
from festflow.health import router as health_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_async_engine(config.DATABASE_URL, pool_pre_ping=True)
    app.state.redis = Redis.from_url(config.REDIS_URL)
    yield
    await app.state.redis.aclose()
    await app.state.engine.dispose()


app = FastAPI(title="FestFlow API", version="0.1.0", lifespan=lifespan)
app.include_router(health_router)
