import asyncio
import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

log = logging.getLogger(__name__)
router = APIRouter()

TIMEOUT_SECONDS = 2


async def check_database(request: Request) -> None:
    async with request.app.state.engine.connect() as connection:
        await connection.execute(text("SELECT postgis_version()"))


async def check_redis(request: Request) -> None:
    await request.app.state.redis.ping()


async def _status(name: str, check: Callable[[Request], Awaitable[None]], request: Request) -> str:
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            await check(request)
    except Exception:
        # Detaliile rămân în loguri; răspunsul este public.
        log.exception("Verificarea %s a eșuat", name)
        return "error"
    return "ok"


# Endpoint operațional, în afara contractului din contracts/.
@router.get("/health", include_in_schema=False)
async def health(request: Request, response: Response) -> dict[str, str]:
    database, redis = await asyncio.gather(
        _status("database", check_database, request),
        _status("redis", check_redis, request),
    )
    healthy = database == redis == "ok"
    if not healthy:
        response.status_code = 503
    return {"status": "ok" if healthy else "error", "database": database, "redis": redis}
