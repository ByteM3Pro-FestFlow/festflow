"""Evenimentul, programul și zonele, așa cum au fost încărcate de `festflow.seed`."""

import json
from datetime import date

from sqlalchemy import Row, exists, func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.errors import not_found
from festflow.models import Artist, Evening, Event, Performance, Zone


async def _events(
    connection: AsyncConnection, event_id: str | None = None
) -> list[schemas.Event]:
    events = select(
        Event,
        func.ST_Y(Event.venue_location).label("lat"),
        func.ST_X(Event.venue_location).label("lon"),
    ).order_by(Event.starts_at, Event.id)
    evenings = select(Evening).order_by(Evening.event_id, Evening.starts_at)
    if event_id is not None:
        events = events.where(Event.id == event_id)
        evenings = evenings.where(Evening.event_id == event_id)
    evenings_by_event: dict[str, list[schemas.Evening]] = {}
    for row in await connection.execute(evenings):
        evenings_by_event.setdefault(row.event_id, []).append(
            schemas.Evening(
                evening=row.evening, starts_at=row.starts_at, ends_at=row.ends_at
            )
        )
    return [
        schemas.Event(
            event_id=row.id,
            name=row.name,
            timezone=row.timezone,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            evenings=evenings_by_event.get(row.id, []),
            venue=schemas.Venue(
                name=row.venue_name, location=schemas.Coordinates(lat=row.lat, lon=row.lon)
            ),
            approach_thresholds_m=row.approach_thresholds_m,
            simulated=row.simulated,
        )
        for row in await connection.execute(events)
    ]


async def list_events(engine: AsyncEngine) -> schemas.EventList:
    async with engine.connect() as connection:
        return schemas.EventList(events=await _events(connection))


async def get_event(engine: AsyncEngine, event_id: str) -> schemas.Event:
    async with engine.connect() as connection:
        events = await _events(connection, event_id)
    if not events:
        raise not_found("Evenimentul")
    return events[0]


async def get_lineup(
    engine: AsyncEngine, event_id: str, evening: date | None = None
) -> schemas.Lineup:
    """Programul întreg sau, dacă se cere, al unei singure seri."""
    performances = (
        select(Performance, Artist.name.label("artist_name"))
        .join(Artist, Artist.id == Performance.artist_id)
        .where(Performance.event_id == event_id)
        .order_by(Performance.starts_at, Performance.id)
    )
    async with engine.connect() as connection:
        if not await connection.scalar(select(exists().where(Event.id == event_id))):
            raise not_found("Evenimentul")
        if evening is not None:
            is_evening = exists().where(Evening.event_id == event_id, Evening.evening == evening)
            if not await connection.scalar(select(is_evening)):
                raise not_found("Seara")
            performances = performances.where(Performance.evening == evening)
        rows = (await connection.execute(performances)).all()
    return schemas.Lineup(
        event_id=event_id,
        performances=[
            schemas.Performance.of(
                performance_id=row.id,
                artist=schemas.Artist(artist_id=row.artist_id, name=row.artist_name),
                stage_zone_id=row.stage_zone_id,
                stage_name=row.stage_name,
                evening=row.evening,
                starts_at=row.starts_at,
                ends_at=row.ends_at,
            )
            for row in rows
        ],
    )


def _zone_feature(row: Row) -> schemas.ZoneFeature:
    return schemas.ZoneFeature(
        type="Feature",
        geometry=json.loads(row.geojson),
        properties=schemas.ZoneProperties.of(
            kind=row.kind,
            id=row.id,
            name=row.name,
            zone_type=row.zone_type,
            requires_ticket=row.requires_ticket,
            capacity=row.capacity,
            area_m2=row.area_m2,
            stage_name=row.stage_name,
            monitor_circle=row.monitor_circle,
        ),
    )


async def get_zones(engine: AsyncEngine, event_id: str) -> schemas.ZoneCollection:
    async with engine.connect() as connection:
        if not await connection.scalar(select(exists().where(Event.id == event_id))):
            raise not_found("Evenimentul")
        rows = await connection.execute(
            # Opțiunea 0 lasă deoparte câmpul „crs”; 15 zecimale păstrează coordonatele neschimbate.
            select(Zone, func.ST_AsGeoJSON(Zone.geometry, 15, 0).label("geojson"))
            .where(Zone.event_id == event_id)
            .order_by(Zone.map_order)
        )
        features = [_zone_feature(row) for row in rows]
    return schemas.ZoneCollection(type="FeatureCollection", features=features)
