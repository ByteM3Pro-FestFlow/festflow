"""Primirea loturilor de evenimente de locație și de citiri de senzor.

Zona de apropiere a unui `approach` (`approach_zone_id`) se păstrează exact cum a venit, dar doar
dacă harta are un element `kind: approach_zone` cu acel `id`; un id necunoscut hărții se păstrează
ca NULL, iar evenimentul este primit ca înainte (contractul: „se tratează ca lipsă”). Nicio
coordonată nu se păstrează pentru un `approach`.
"""

from typing import Any
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from festflow import schemas
from festflow.models import Device, LocationEvent, QueueReading, Sensor, SensorReading, Zone
from festflow.services import content, evening_lock, queues

# Contractul cere un `id` în fiecare refuz, dar un element stricat poate să nu aibă unul.
NO_ID = UUID(int=0)

_event = TypeAdapter(schemas.LocationEvent)
_reading = TypeAdapter(schemas.SensorReading)
_queue_reading = TypeAdapter(schemas.QueueReading)
_uuid = TypeAdapter(schemas.Uuid)


def _id_of(item: Any, key: str = "id") -> UUID:
    try:
        return _uuid.validate_python(item[key])
    except (KeyError, TypeError, IndexError, ValidationError):
        return NO_ID


def _row(event: schemas.LocationEvent) -> dict[str, Any]:
    position = getattr(event, "position", None)
    zone = getattr(event, "approach_zone_id", None)
    known = {zone_id for zone_id, _ in content.map_approach_zones()}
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
        "approach_zone_id": zone if zone in known else None,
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
                rows[reading.id] = {
                    name: value
                    for name, value in dict(reading).items()
                    if name not in schemas.UNSTORED_READING_FIELDS
                }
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


async def ingest_queue_readings(engine: AsyncEngine, items: list[Any]) -> schemas.IngestResult:
    """Aceleași reguli ca la citirile senzorilor; `id`-ul unui refuz este `reading_id`."""
    rejected: list[schemas.IngestRejection] = []
    readings: list[schemas.QueueReading] = []
    for item in items:
        try:
            readings.append(_queue_reading.validate_python(item))
        except ValidationError:
            rejected.append(
                schemas.IngestRejection(id=_id_of(item, "reading_id"), reason="invalid")
            )

    known = queues.points()
    rows: dict[UUID, dict[str, Any]] = {}
    duplicates = 0
    for reading in readings:
        if reading.poi_id not in known:
            rejected.append(schemas.IngestRejection(id=reading.reading_id, reason="unknown_poi"))
        elif reading.reading_id in rows:
            duplicates += 1
        else:
            row = dict(reading)
            rows[reading.reading_id] = {"id": row.pop("reading_id"), **row}

    accepted = 0
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        if rows:
            written = await connection.scalars(
                insert(QueueReading)
                .on_conflict_do_nothing(index_elements=[QueueReading.id])
                .returning(QueueReading.id),
                sorted(rows.values(), key=lambda row: row["id"]),
            )
            accepted = len(written.all())
    return schemas.IngestResult(
        accepted=accepted, duplicates=duplicates + len(rows) - accepted, rejected=rejected
    )
