"""Fluxul live al panoului: ceasul, punctele, ocuparea și sosirile, o dată pe secundă reală."""

import asyncio
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from hashlib import blake2s
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.services import clock as event_clock
from festflow.services import estimates, figures
from festflow.services.clock import Clock
from festflow.services.figures import Snapshot
from festflow.services.visits import latest_event

TICK_SECONDS = 1.0
# Panoul recitește prin REST cifrele mai grele, deci nu i se cere asta la fiecare secundă.
AGGREGATES_SECONDS = 5.0
# Un punct mai imprecis nu se folosește la poziție (contracts/openapi.yaml, `Position`).
MAX_ACCURACY_M = 50


@dataclass(frozen=True)
class Frame:
    snapshot: Snapshot
    positions: dict[UUID, tuple[float, float]]


async def load_positions(
    connection: AsyncConnection, clock: Clock
) -> dict[UUID, tuple[float, float]]:
    """Ultima poziție destul de precisă a fiecărui telefon, ca `(lat, lon)`."""
    latest = latest_event(
        clock,
        "position",
        where=lambda event: event.position.is_not(None) & (event.accuracy_m <= MAX_ACCURACY_M),
    ).subquery()
    rows = await connection.execute(
        select(
            latest.c.device_id,
            latest.c.time_basis,
            latest.c.occurred_at,
            func.ST_Y(latest.c.position).label("lat"),
            func.ST_X(latest.c.position).label("lon"),
        )
    )
    found = {}
    for row in rows:
        at = clock.to_event(row.occurred_at, row.time_basis)
        if at <= clock.now and (row.device_id not in found or at > found[row.device_id][0]):
            found[row.device_id] = (at, (row.lat, row.lon))
    return {device_id: place for device_id, (_, place) in found.items()}


class LiveHub:
    """Citește baza cel mult o dată pe secundă, oricâte panouri ar fi deschise."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        self.lock = asyncio.Lock()
        self.frames: dict[str, tuple[float, Frame]] = {}

    async def require_event(self, event_id: str) -> None:
        async with self.engine.connect() as connection:
            await figures.require_event(connection, event_id)

    async def frame(self, event_id: str) -> Frame:
        async with self.lock:
            taken_at, frame = self.frames.get(event_id, (0.0, None))
            if frame is None or time.monotonic() - taken_at >= TICK_SECONDS * 0.9:
                taken_at = time.monotonic()
                async with self.engine.connect() as connection:
                    snapshot = await figures.load_snapshot(connection, event_id)
                    frame = Frame(snapshot, await load_positions(connection, snapshot.clock))
                self.frames[event_id] = (taken_at, frame)
            return frame


def live_positions(frame: Frame, key: bytes) -> schemas.LivePositions:
    """`key` este al conexiunii: același telefon are alt `dot_id` în alt panou sau după reconectare."""
    snapshot = frame.snapshot
    now = snapshot.clock.now
    dots = []
    for phone in snapshot.phones:
        place = frame.positions.get(phone.device_id)
        inside = any(
            visit.zone_id == snapshot.perimeter_id and visit.includes(now)
            for visit in phone.visits
        )
        if place is not None and inside:
            dots.append(
                schemas.LiveDot.of(
                    dot_id=blake2s(phone.device_id.bytes, key=key, digest_size=8).hexdigest(),
                    lat=place[0],
                    lon=place[1],
                    audience=phone.audience,
                    virtual=phone.virtual,
                    puppet_device_id=phone.device_id if phone.puppet else None,
                )
            )
    # Ordinea din bază ar lega punctele între două conexiuni.
    dots.sort(key=lambda dot: dot.dot_id)
    return schemas.LivePositions(as_of=now, dots=dots)


def whereabouts(snapshot: Snapshot) -> dict[UUID, str]:
    """În ce zonă se află acum fiecare telefon; cele de pe promenadă lipsesc."""
    now = snapshot.clock.now
    return {
        phone.device_id: visit.zone_id
        for phone in snapshot.phones
        for visit in phone.visits
        if visit.zone_id != snapshot.perimeter_id and visit.includes(now)
    }


def zone_activity(
    snapshot: Snapshot, before: dict[UUID, str], after: dict[UUID, str]
) -> schemas.ZoneActivity | None:
    """Cine și-a schimbat zona între două momente, ca numere; `None` dacă nimeni."""
    moved = {
        device_id
        for device_id in before.keys() | after.keys()
        if before.get(device_id) != after.get(device_id)
    }
    if not moved:
        return None
    entered: dict[str, int] = {}
    left: dict[str, int] = {}
    for device_id in moved:
        if zone_id := after.get(device_id):
            entered[zone_id] = entered.get(zone_id, 0) + 1
        if zone_id := before.get(device_id):
            left[zone_id] = left.get(zone_id, 0) + 1
    return schemas.ZoneActivity(
        as_of=snapshot.clock.now,
        zones=[
            schemas.ZoneChange(
                zone_id=zone.id,
                entered=estimates.small_count(entered.get(zone.id, 0)),
                left=estimates.small_count(left.get(zone.id, 0)),
            )
            for zone in snapshot.zones
            if zone.id in entered or zone.id in left
        ],
        puppets=[
            schemas.PuppetMove.of(
                device_id=phone.device_id,
                label=phone.label,
                from_zone_id=before.get(phone.device_id),
                to_zone_id=after.get(phone.device_id),
            )
            for phone in snapshot.phones
            if phone.puppet and phone.device_id in moved
        ],
    )


def _message(name: str, data: schemas.Output) -> str:
    return f"event: {name}\ndata: {data.model_dump_json(exclude_none=True)}\n\n"


async def messages(hub: LiveHub, event_id: str) -> AsyncIterator[str]:
    """Mesajele unei conexiuni: întâi starea completă, apoi doar ce se schimbă."""
    key = secrets.token_bytes(16)
    anchors = occupancy = before = None
    aggregates_at, aggregates_of = 0.0, None
    while True:
        started = time.monotonic()
        frame = await hub.frame(event_id)
        snapshot = frame.snapshot
        if snapshot.clock.anchors != anchors:
            anchors = snapshot.clock.anchors
            yield _message("clock", event_clock.describe(snapshot.clock))
        yield _message("positions", live_positions(frame, key))
        figure = figures.occupancy(snapshot)
        content = figure.model_dump(exclude={"as_of"})
        if content != occupancy:
            occupancy = content
            yield _message("occupancy", figure)
        after = whereabouts(snapshot)
        if before is not None and (activity := zone_activity(snapshot, before, after)):
            yield _message("zone_activity", activity)
        before = after
        # Duratele cresc cu ceasul, deci se recitesc cât timp acesta merge.
        if started - aggregates_at >= AGGREGATES_SECONDS and snapshot.clock.now != aggregates_of:
            aggregates_at, aggregates_of = started, snapshot.clock.now
            yield _message(
                "aggregates_updated",
                schemas.AggregatesUpdated(
                    as_of=snapshot.clock.now, topics=["dwell", "visitor_split"]
                ),
            )
        await asyncio.sleep(max(0.0, TICK_SECONDS - (time.monotonic() - started)))
