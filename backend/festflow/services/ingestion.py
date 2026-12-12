"""Primirea loturilor de evenimente de locație și de citiri de senzor."""

from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from festflow import schemas
from festflow.models import Device, LocationEvent, Sensor, SensorReading, Zone
from festflow.services import evening_lock

# Contractul cere un `id` în fiecare refuz, dar un element stricat poate să nu aibă unul.
NO_ID = UUID(int=0)

_event = TypeAdapter(schemas.LocationEvent)
_reading = TypeAdapter(schemas.SensorReading)
_uuid = TypeAdapter(schemas.Uuid)


def _id_of(item: Any) -> UUID:
    try:
        return _uuid.validate_python(item["id"])
    except (KeyError, TypeError, IndexError, ValidationError):
        return NO_ID


def _row(event: schemas.LocationEvent) -> dict[str, Any]:
    position = getattr(event, "position", None)
    return {
        "id": event.id,
        "device_id": event.device_id,
        "type": event.type,
        "occurred_at": event.occurred_at,
        "time_basis": event.time_basis,
        "zone_id": getattr(event, "zone_id", None),
        "position": position and f"SRID=4326;POINT({position.lon!r} {position.lat!r})",
        "accuracy_m": position and position.accuracy_m,
        "distance_m": getattr(event, "distance_m", None),
        "eta_seconds": getattr(event, "eta_seconds", None),
    }


async def ingest_location_events(engine: AsyncEngine, items: list[Any]) -> schemas.IngestResult:
    """Scrie evenimentele noi; fiecare element ajunge în exact una dintre cele trei numărători."""
    rejected: list[schemas.IngestRejection] = []
    events: list[schemas.LocationEvent] = []
    for item in items:
        try:
            events.append(_event.validate_python(item))
        except ValidationError:
            rejected.append(schemas.IngestRejection(id=_id_of(item), reason="invalid"))

    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        devices = set(
            await connection.scalars(
                select(Device.id).where(Device.id.in_({event.device_id for event in events}))
            )
        )
        zones = set(await connection.scalars(select(Zone.id)))
        rows: dict[UUID, dict[str, Any]] = {}
        duplicates = 0
        for event in events:
            row = _row(event)
            if event.device_id not in devices:
                rejected.append(schemas.IngestRejection(id=event.id, reason="unknown_device"))
            elif row["zone_id"] is not None and row["zone_id"] not in zones:
                rejected.append(schemas.IngestRejection(id=event.id, reason="unknown_zone"))
            elif event.id in rows:
                duplicates += 1
            else:
                rows[event.id] = row

        accepted = 0
        if rows:
            written = await connection.scalars(
                insert(LocationEvent)
                .on_conflict_do_nothing(index_elements=[LocationEvent.id])
                .returning(LocationEvent.id),
                # Aceeași ordine în orice lot: două retrimiteri simultane nu se blochează reciproc.
                sorted(rows.values(), key=lambda row: row["id"]),
            )
            accepted = len(written.all())
    return schemas.IngestResult(
        accepted=accepted, duplicates=duplicates + len(rows) - accepted, rejected=rejected
    )


async def ingest_sensor_readings(engine: AsyncEngine, items: list[Any]) -> schemas.IngestResult:
    """Aceleași reguli ca la evenimentele de locație."""
    rejected: list[schemas.IngestRejection] = []
    readings: list[schemas.SensorReading] = []
    for item in items:
        try:
            readings.append(_reading.validate_python(item))
        except ValidationError:
            rejected.append(schemas.IngestRejection(id=_id_of(item), reason="invalid"))

    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        sensors = set(await connection.scalars(select(Sensor.id)))
        rows: dict[UUID, dict[str, Any]] = {}
        duplicates = 0
        for reading in readings:
            if reading.sensor_id not in sensors:
                rejected.append(schemas.IngestRejection(id=reading.id, reason="unknown_sensor"))
            elif reading.id in rows:
                duplicates += 1
            else:
                rows[reading.id] = dict(reading)
        accepted = 0
        if rows:
            written = await connection.scalars(
                insert(SensorReading)
                .on_conflict_do_nothing(index_elements=[SensorReading.id])
                .returning(SensorReading.id),
                sorted(rows.values(), key=lambda row: row["id"]),
            )
            accepted = len(written.all())
    return schemas.IngestResult(
        accepted=accepted, duplicates=duplicates + len(rows) - accepted, rejected=rejected
    )
