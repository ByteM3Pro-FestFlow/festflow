from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from festflow import config, mcp_server
from festflow.health import router as health_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_async_engine(config.DATABASE_URL, pool_pre_ping=True)
    app.state.redis = Redis.from_url(config.REDIS_URL)
    async with mcp_server.running(app):
        yield
    await app.state.redis.aclose()
    await app.state.engine.dispose()


# Cine deschide adresa în browser vede că API-ul merge, nu un 404.
async def root() -> dict[str, str]:
    return {"service": "FestFlow API", "health": "/health", "docs": "/docs"}


def create_app() -> FastAPI:
    app = FastAPI(
        title="FestFlow API",
        version="0.1.0",
        lifespan=lifespan,
        # În spatele tunelului, redirecționarea ar trimite clientul, cu tot cu token, pe http://.
        redirect_slashes=False,
    )
    app.include_router(health_router)
    app.add_api_route("/", root, include_in_schema=False)
    mcp_server.install(app)
    return app


app = create_app()
