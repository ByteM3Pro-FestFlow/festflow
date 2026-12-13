"""Fluxul live al panoului: ceasul, punctele, ocuparea, sosirile și contoarele porților, o dată
pe secundă reală."""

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
from festflow.services import estimates, figures, operations, sensors
from festflow.services.clock import Clock
from festflow.services.figures import Snapshot
from festflow.services.visits import Phone, latest_event

TICK_SECONDS = 1.0
# Panoul recitește prin REST cifrele mai grele, deci nu i se cere asta la fiecare secundă.
AGGREGATES_SECONDS = 5.0
# Un punct mai imprecis nu se folosește la poziție (contracts/openapi.yaml, `Position`).
MAX_ACCURACY_M = 50


@dataclass(frozen=True)
class Frame:
    """O citire, cu tot ce este la fel pentru toate panourile."""

    snapshot: Snapshot
    dots: list[tuple[Phone, float, float]]
    occupancy: schemas.Occupancy
    whereabouts: dict[UUID, str]
    """În ce zonă se află acum fiecare telefon; cele de pe promenadă lipsesc."""
    version: int
    """Se schimbă odată cu orice vizită sau factor, deci și cu timpul petrecut și seriile."""
    sensors: schemas.SensorCounts
    readings: tuple
    """Se schimbă la orice citire nouă de senzor."""
    picture: operations.Picture | None = None
    """Ultimul tablou operațional; lipsește înainte de primul."""


def build_frame(
    snapshot: Snapshot,
    positions: dict[UUID, tuple[float, float]],
    picture: operations.Picture | None = None,
) -> Frame:
    now = snapshot.clock.now
    dots = []
    whereabouts = {}
    for phone in snapshot.phones:
        here = {visit.zone_id for visit in phone.visits if visit.includes(now)}
        if snapshot.perimeter_id in here and phone.device_id in positions:
            dots.append((phone, *positions[phone.device_id]))
        for zone_id in here - {snapshot.perimeter_id}:
            whereabouts[phone.device_id] = zone_id
    visits = sum(hash((phone.device_id, phone.audience, *phone.visits)) for phone in snapshot.phones)
    night = snapshot.night
    return Frame(
        snapshot=snapshot,
        dots=dots,
        occupancy=figures.occupancy(snapshot),
        whereabouts=whereabouts,
        version=hash((visits, *(scale.factor for scale in snapshot.scaling))),
        sensors=sensors.counts(snapshot.event_id, snapshot.clock, night, night.opens_at, snapshot.gates),
        readings=sensors.version(snapshot.gates),
        picture=picture,
    )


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
                async with self.engine.connect() as connection:
                    snapshot = await figures.load_snapshot(connection, event_id)
                    frame = build_frame(
                        snapshot,
                        await load_positions(connection, snapshot.clock),
                        await operations.latest(connection, event_id, snapshot.clock),
                    )
                # Vârsta se numără de la sfârșitul citirii. Altfel, o citire lungă ar fi deja veche
                # când e gata, iar fiecare panou care așteaptă ar relua-o.
                self.frames[event_id] = (time.monotonic(), frame)
            return frame


def live_positions(frame: Frame, key: bytes) -> schemas.LivePositions:
    """`key` este al conexiunii: același telefon are alt `dot_id` în alt panou sau după reconectare."""
    dots = [
        schemas.LiveDot.of(
            dot_id=blake2s(phone.device_id.bytes, key=key, digest_size=8).hexdigest(),
            lat=lat,
            lon=lon,
            audience=phone.audience,
            virtual=phone.virtual,
            puppet_device_id=phone.device_id if phone.puppet else None,
        )
        for phone, lat, lon in frame.dots
    ]
    # Ordinea din bază ar lega punctele între două conexiuni.
    dots.sort(key=lambda dot: dot.dot_id)
    return schemas.LivePositions(as_of=frame.snapshot.clock.now, dots=dots)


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


class Listeners:
    """Mesajele pe care le trimite un serviciu, nu citirea de fiecare secundă: `agent`, de exemplu.

    Fiecare conexiune deschisă are coada ei. Un mesaj publicat ajunge doar la conexiunile deschise
    atunci; la conectare, starea completă se citește din bază. Este una pe proces, nu una pe
    aplicație, ca un serviciu să poată publica fără cerere, de exemplu din bucla agentului.
    """

    def __init__(self) -> None:
        self.queues: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[str]]]] = {}

    def subscribe(self, event_id: str) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue()
        self.queues.setdefault(event_id, set()).add((asyncio.get_running_loop(), queue))
        return queue

    def unsubscribe(self, event_id: str, queue: asyncio.Queue[str]) -> None:
        listening = self.queues.get(event_id, set())
        listening -= {entry for entry in listening if entry[1] is queue}
        if not listening:
            self.queues.pop(event_id, None)

    def publish(self, event_id: str, name: str, data: schemas.Output) -> None:
        text = _message(name, data)
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        for loop, queue in list(self.queues.get(event_id, ())):
            if loop is running:
                queue.put_nowait(text)
            elif loop.is_closed():
                # Bucla conexiunii s-a încheiat fără să-și închidă coada.
                self.unsubscribe(event_id, queue)
            else:
                # O coadă asyncio nu se atinge din alt fir.
                loop.call_soon_threadsafe(queue.put_nowait, text)


LISTENERS = Listeners()


def publish(event_id: str, name: str, data: schemas.Output) -> None:
    """Trimite mesajul tuturor panourilor deschise pe eveniment. Se apelează după `commit`."""
    LISTENERS.publish(event_id, name, data)


async def announce_reset(engine: AsyncEngine) -> None:
    """După golirea serii (după `commit`): un singur `operations_updated` la fiecare conexiune
    deschisă, cu `operations.RESET_TOPICS` (toate subiectele din contract, printre care
    `decisions`), ca panoul să recitească tabloul și lista deciziilor, golite. Este singurul anunț
    al golirii.

    Se trimite și fără tablou, la orice eveniment cu panouri deschise: contractul anunță golirea,
    nu doar dispariția tabloului. Tura care vede apoi tabloul lipsă nu mai trimite nimic.
    """
    async with engine.connect() as connection:
        now = (await event_clock.current(connection)).now
    message = schemas.OperationsUpdated(as_of=now, topics=list(operations.RESET_TOPICS))
    for event_id in list(LISTENERS.queues):
        publish(event_id, "operations_updated", message)


async def _agent(hub: LiveHub, event_id: str) -> str:
    """Starea agentului, ca la `GET .../agent/mode`; fără rând, cea implicită."""
    # Importul stă aici: `agent_state` publică prin acest modul.
    from festflow.services import agent_state

    async with hub.engine.connect() as connection:
        return _message("agent", await agent_state.get(connection, event_id))


async def messages(hub: LiveHub, event_id: str) -> AsyncIterator[str]:
    """Mesajele unei conexiuni: întâi starea completă, apoi doar ce se schimbă."""
    # Coada se deschide înaintea citirii stării agentului, ca o schimbare de între ele să nu se piardă.
    queue = LISTENERS.subscribe(event_id)
    try:
        async for message in _ticks(hub, event_id, queue):
            yield message
    finally:
        LISTENERS.unsubscribe(event_id, queue)


async def _ticks(hub: LiveHub, event_id: str, queue: asyncio.Queue[str]) -> AsyncIterator[str]:
    key = secrets.token_bytes(16)
    anchors = occupancy = before = counted = None
    aggregates_at, aggregates_of = 0.0, None
    pictured = None
    greeted = False
    while True:
        started = time.monotonic()
        frame = await hub.frame(event_id)
        snapshot = frame.snapshot
        if snapshot.clock.anchors != anchors:
            anchors = snapshot.clock.anchors
            yield _message("clock", event_clock.describe(snapshot.clock))
        yield _message("positions", live_positions(frame, key))
        content = frame.occupancy.model_copy(update={"as_of": None})
        if content != occupancy:
            occupancy = content
            yield _message("occupancy", frame.occupancy)
        if before is not None and (
            activity := zone_activity(snapshot, before, frame.whereabouts)
        ):
            yield _message("zone_activity", activity)
        before = frame.whereabouts
        # O citire nouă se anunță chiar dacă nu schimbă nicio cifră; o stare schimbată, la fel.
        heard = (frame.readings, frame.sensors.model_copy(update={"as_of": None}))
        if heard != counted:
            counted = heard
            yield _message("sensors", frame.sensors)
        # Duratele cresc cu ceasul; cât stă, se recitesc doar dacă a sosit ceva nou.
        state = (snapshot.clock.now, frame.version)
        if started - aggregates_at >= AGGREGATES_SECONDS and state != aggregates_of:
            aggregates_at, aggregates_of = started, state
            yield _message(
                "aggregates_updated",
                schemas.AggregatesUpdated(
                    as_of=snapshot.clock.now,
                    topics=["dwell", "arrivals", "visitor_split", "forecast", "data_quality"],
                ),
            )
        # Un tablou nou (sau unul care a trecut între la zi și vechi) se anunță o dată pe tură,
        # deci cel mult o dată pe secundă oricâte sosesc; unul ignorat nu schimbă nimic. Un tablou
        # dispărut (golirea serii) l-a anunțat deja `announce_reset`, prin coadă.
        if (picture := frame.picture) is None:
            pictured = None
        elif (shown := (picture.run_id, picture.as_of, picture.fresh, picture.body)) != pictured:
            pictured = shown
            yield _message(
                "operations_updated",
                schemas.OperationsUpdated(as_of=picture.as_of, topics=list(operations.TOPICS)),
            )
        # Starea agentului vine la conectare după celelalte mesaje ale primei ture; apoi, doar
        # când se schimbă, prin coadă.
        if not greeted:
            greeted = True
            yield await _agent(hub, event_id)
        # Până la următoarea citire, mesajele publicate pleacă imediat ce sosesc.
        deadline = started + TICK_SECONDS
        while True:
            while not queue.empty():
                yield queue.get_nowait()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                await asyncio.sleep(0)
                break
            try:
                yield await asyncio.wait_for(queue.get(), remaining)
            except TimeoutError:
                break
