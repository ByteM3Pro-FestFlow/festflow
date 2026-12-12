"""Starea sistemului și calitatea datelor: aceeași sursă pentru REST și MCP."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field
from redis.asyncio import Redis
from sqlalchemy import exists, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from festflow.models import LocationEvent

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
        description="Dacă a sosit cel puțin un eveniment de locație, real sau simulat."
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


async def has_location_events(engine: AsyncEngine) -> bool | None:
    """`None` înseamnă că nu se poate afla: baza de date nu răspunde sau nu are încă tabelele."""
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS), engine.connect() as connection:
            return bool(await connection.scalar(select(exists(select(LocationEvent.id)))))
    except Exception:
        log.exception("Evenimentele de locație nu pot fi citite")
        return None


async def get_data_quality(engine: AsyncEngine, redis: Redis) -> DataQuality:
    # Prospețimea, eșantionul și scalarea vin cu taskurile 11 și 16, după schema `DataQuality`
    # din contract. Până atunci se spune doar dacă a sosit ceva.
    status, has_events = await asyncio.gather(
        get_system_status(engine, redis), has_location_events(engine)
    )
    if has_events is None:
        message = "Baza de date nu poate fi citită, deci nu se știe dacă există date despre vizitatori."
    elif has_events:
        message = "Există evenimente de locație, dar cifrele nu se calculează încă din ele."
    else:
        message = "Nu există încă date despre vizitatori, nici reale, nici simulate."
    return DataQuality(
        checked_at=datetime.now(UTC),
        system=status,
        has_visitor_data=bool(has_events),
        message=f"{message} Nu se poate da nicio cifră de ocupare, timp petrecut, sosiri sau prognoză.",
    )
