"""Evenimentul, programul și zonele, așa cum au fost încărcate de `festflow.seed`.

Punctele de interes nu au tabel: sunt elementele `poi` din harta din `seed_data`, neschimbate
și în ordinea din hartă. Punctele unui eveniment sunt cele ale căror zone sunt ale lui, ca la
cozi (`services/queues.py`). Un filtru care nu găsește nimic întoarce o listă goală.
"""

import json
from collections.abc import Collection, Iterable
from datetime import date
from functools import cache
from pathlib import Path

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


@cache
def map_pois() -> tuple[schemas.PoiFeature, ...]:
    """Elementele `poi` din harta demo, în ordinea din hartă."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    return tuple(
        schemas.PoiFeature.model_validate(feature)
        for feature in demo_map["features"]
        if feature["properties"]["kind"] == "poi"
    )


@cache
def map_approach_zones() -> tuple[tuple[str, str], ...]:
    """Zonele de apropiere din harta demo, `(id, gate_id)`, în ordinea din hartă."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    return tuple(
        (feature["properties"]["id"], feature["properties"]["gate_id"])
        for feature in demo_map["features"]
        if feature["properties"]["kind"] == "approach_zone"
    )


@cache
def map_gates() -> tuple[tuple[str, str | None], ...]:
    """Porțile din harta demo, `(id, name)`, în ordinea din hartă."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    return tuple(
        (feature["properties"]["id"], feature["properties"].get("name"))
        for feature in demo_map["features"]
        if feature["properties"]["kind"] == "gate"
    )


def select_pois(
    features: Iterable[schemas.PoiFeature],
    event_zone_ids: Collection[str],
    category: str | None = None,
    zone_id: str | None = None,
) -> list[schemas.PoiFeature]:
    """Punctele din zonele evenimentului care trec de ambele filtre, în ordinea primită."""
    return [
        feature
        for feature in features
        if feature.properties.zone_id in event_zone_ids
        and (category is None or feature.properties.category == category)
        and (zone_id is None or feature.properties.zone_id == zone_id)
    ]


async def _event_zone_ids(engine: AsyncEngine, event_id: str) -> set[str]:
    async with engine.connect() as connection:
        if not await connection.scalar(select(exists().where(Event.id == event_id))):
            raise not_found("Evenimentul")
        return set(await connection.scalars(select(Zone.id).where(Zone.event_id == event_id)))


async def get_pois(
    engine: AsyncEngine,
    event_id: str,
    category: str | None = None,
    zone_id: str | None = None,
) -> schemas.PoiCollection:
    zone_ids = await _event_zone_ids(engine, event_id)
    features = select_pois(map_pois(), zone_ids, category, zone_id)
    return schemas.PoiCollection(type="FeatureCollection", features=features)
