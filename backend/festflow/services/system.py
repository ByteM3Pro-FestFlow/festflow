"""Starea sistemului pentru `GET /health`, operațional și în afara contractului.

Calitatea datelor din contract (`DataQuality`) stă în `festflow/services/data_quality.py`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 2

Status = Literal["ok", "error"]


class SystemStatus(BaseModel):
    status: Status = Field(description="„ok” doar dacă răspund și baza de date, și Redis.")
    database: Status = Field(description="Dacă PostgreSQL cu PostGIS răspunde.")
    redis: Status = Field(description="Dacă Redis răspunde.")


async def check_database(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        await connection.execute(text("SELECT postgis_version()"))


async def check_redis(redis: Redis) -> None:
    await redis.ping()


async def _status(name: str, check: Callable[[], Awaitable[None]]) -> Status:
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            await check()
    except Exception:
        # Detaliile rămân în loguri; răspunsurile ies din server.
        log.exception("Verificarea %s a eșuat", name)
        return "error"
    return "ok"


async def get_system_status(engine: AsyncEngine, redis: Redis) -> SystemStatus:
    database, redis_status = await asyncio.gather(
        _status("database", lambda: check_database(engine)),
        _status("redis", lambda: check_redis(redis)),
    )
    healthy = database == redis_status == "ok"
    return SystemStatus(status="ok" if healthy else "error", database=database, redis=redis_status)
