"""Starea sistemului și calitatea datelor: aceeași sursă pentru REST și MCP."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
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


class DataQuality(BaseModel):
    checked_at: datetime = Field(description="Momentul verificării, în UTC.")
    system: SystemStatus
    has_visitor_data: bool = Field(
        description="Dacă există date despre vizitatori din care se pot calcula cifre."
    )
    message: str = Field(description="Ce se poate și ce nu se poate afirma pe baza datelor.")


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


async def get_data_quality(engine: AsyncEngine, redis: Redis) -> DataQuality:
    # Ingestia nu există încă, deci nici date. Cine o adaugă (taskul 8) înlocuiește
    # valorile de mai jos cu prospețimea și eșantionul citite din baza de date.
    return DataQuality(
        checked_at=datetime.now(UTC),
        system=await get_system_status(engine, redis),
        has_visitor_data=False,
        message=(
            "Nu există încă date despre vizitatori, nici reale, nici simulate. "
            "Nu se poate da nicio cifră de ocupare, timp petrecut, sosiri sau prognoză."
        ),
    )
