"""Cifrele din vizite și de la senzori: ocupare, timp petrecut, bilet sau promenadă, contoarele
porților, statisticile unui telefon.

Seara implicită (contracts/README.md, „Seara implicită”) se alege în `_evening`, după „acum” de
pe ceasul evenimentului și după ferestrele din `Event.evenings`:

- seara în curs, dacă `starts_at` ≤ acum < `ends_at`;
- între două seri, cea abia încheiată, până la 12:00 ora locală (`Event.timezone`, cu zoneinfo)
  din ziua locală a lui `ends_at`; de la 12:00, următoarea. Dacă seara se încheie la 12:00 sau
  mai târziu, următoarea se alege imediat;
- înainte de prima seară, prima; după ultima, chiar și după 12:00, ultima.

Fiecare seară are deci o fereastră `[opens_at, closes_at)`: de la momentul în care regula trece
la ea până la cel în care trece la următoarea. Prima seară se deschide de la început, iar ultima
nu se închide niciodată. O citire de la o poartă sau de la o coadă ține de seara a cărei
fereastră îi cuprinde momentul, deci de cea pe care regula o alege atunci; o citire exact la
trecere ține de seara nouă. Pe aceeași fereastră se numără și factorul de scalare. Curbele,
seriile și vizitele din telefoane rămân tăiate între `starts_at` și `ends_at`.

Contractul nu spune ce se întâmplă dacă seara următoare începe înainte de 12:00: atunci regula
seriei în curs are întâietate, iar trecerea vine la `starts_at` al ei.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from statistics import median
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.errors import not_found
from festflow.models import Device, Evening, Event, Zone
from festflow.services import clock as event_clock
from festflow.services import estimates, queues, sensors
from festflow.services.clock import Clock
from festflow.services.sensors import Gate
from festflow.services.visits import Phone, Visit, load_phones

INTERVAL = timedelta(minutes=15)
TREND_WINDOW = timedelta(minutes=15)
TREND_FLAT = 0.05
DEPARTED_WINDOW = timedelta(hours=1)
# Prima seară nu are una înainte: citirile ei se numără de la început.
FIRST_OPENING = datetime(2000, 1, 1, tzinfo=UTC)
# Ultima seară nu are una după: rămâne seara implicită și adună citirile oricât de târzii.
LAST_CLOSING = datetime.max.replace(tzinfo=UTC)
# Ora locală de la care seara abia încheiată lasă locul celei următoare.
SWITCH_AT = time(12)


async def require_event(connection: AsyncConnection, event_id: str) -> None:
    if await connection.scalar(select(Event.id).where(Event.id == event_id)) is None:
        raise not_found("Evenimentul")


@dataclass(frozen=True)
class Night:
    """O seară din `Event.evenings`, cu fereastra citirilor ei.

    `starts_at` și `ends_at` taie curbele, seriile și vizitele. `opens_at` și `closes_at` sunt
    momentele în care regula serii implicite trece la ea și de la ea: citirile de la porți și de la
    cozi cu momentul în `[opens_at, closes_at)` sunt ale ei.
    """

    evening: date
    starts_at: datetime
    ends_at: datetime
    opens_at: datetime
    closes_at: datetime


def _switch(ended: Row, following: Row, zone: ZoneInfo) -> datetime:
    """Momentul în care seara implicită trece de la `ended` la `following`.

    La 12:00 ora locală din ziua locală a lui `ends_at`, calculat cu fusul orar al locului, nu
    cu un decalaj fix: în iulie, la București, este 09:00 UTC, iar iarna 10:00 UTC. O seară
    încheiată la 12:00 sau mai târziu lasă locul imediat; o seară următoare care începe înainte
    de 12:00 îl ia de la `starts_at`, fiindcă seara în curs are întâietate.
    """
    noon = datetime.combine(ended.ends_at.astimezone(zone).date(), SWITCH_AT, zone)
    return min(max(noon, ended.ends_at), following.starts_at)


def windows(rows: list[Row], timezone: str) -> list[Night]:
    """Serile, în ordinea începutului, fiecare cu fereastra ei."""
    zone = ZoneInfo(timezone)
    switches = [_switch(ended, following, zone) for ended, following in pairwise(rows)]
    opens = [FIRST_OPENING, *switches]
    closes = [*switches, LAST_CLOSING]
    return [
        Night(row.evening, row.starts_at, row.ends_at, opens_at, closes_at)
        for row, opens_at, closes_at in zip(rows, opens, closes, strict=True)
    ]


def choose(nights: list[Night], asked: date | None, now: datetime) -> Night | None:
    """Seara cerută sau, fără ea, cea a cărei fereastră cuprinde `now`."""
    if asked is not None:
        return next((night for night in nights if night.evening == asked), None)
    return next((night for night in nights if now < night.closes_at), None)


async def _evening(
    connection: AsyncConnection, event_id: str, asked: date | None, now: datetime
) -> Night:
    """Seara cerută; fără ea, seara implicită de la `now` (regula de la începutul fișierului)."""
    timezone = await connection.scalar(select(Event.timezone).where(Event.id == event_id))
    rows = (
        await connection.execute(
            select(Evening.evening, Evening.starts_at, Evening.ends_at)
            .where(Evening.event_id == event_id)
            .order_by(Evening.starts_at)
        )
    ).all()
    night = choose(windows(rows, timezone), asked, now) if rows else None
    if night is None:
        raise not_found("Seara")
    return night


async def _zones(
    connection: AsyncConnection, event_id: str, only: str | None = None
) -> tuple[str | None, list[Row]]:
    """Id-ul perimetrului și zonele, în ordinea din hartă."""
    rows = (
        await connection.execute(
            select(
                Zone.id, Zone.kind, Zone.name, Zone.zone_type, Zone.requires_ticket,
                Zone.capacity, Zone.stage_name,
            )  # fmt: skip
            .where(Zone.event_id == event_id)
            .order_by(Zone.map_order)
        )
    ).all()
    perimeter_id = next((row.id for row in rows if row.kind == "perimeter"), None)
    zones = [row for row in rows if row.kind == "zone" and only in (None, row.id)]
    if only is not None and not zones:
        raise not_found("Zona")
    return perimeter_id, zones


def _simulated(clock: Clock, phones: Iterable[Phone]) -> bool:
    return clock.simulated or any(phone.virtual for phone in phones)


def _durations(
    visits: list[Visit], zone_id: str | None, night: Night, now: datetime
) -> list[float]:
    """Cât a ținut, în seara dată, fiecare vizită într-o zonă."""
    return [
        seconds
        for visit in visits
        if visit.zone_id == zone_id
        and (seconds := visit.seconds_within(night.starts_at, night.ends_at, now)) is not None
    ]


def _one_by_one(
    visits: list[Visit], perimeter_id: str | None, zone_ids: set[str], night: Night, now: datetime
) -> tuple[list[schemas.VisitorVisit], schemas.VisitorStay | None]:
    """Vizitele unui telefon din seara dată, una câte una, și intervalul lui din perimetru.

    Sunt aceleași vizite ca în `_durations`, tăiate la fel: la marginile serii și la `now`.
    """
    parts = [
        (visit.zone_id, part)
        for visit in visits
        if (part := visit.within(night.starts_at, night.ends_at, now)) is not None
    ]
    inside = [part for zone_id, part in parts if zone_id == perimeter_id]
    in_zones = [
        schemas.VisitorVisit(zone_id=zone_id, start=start, end=end)
        for zone_id, (start, end) in sorted(parts, key=lambda visit: visit[1])
        if zone_id in zone_ids
    ]
    if not inside:
        return in_zones, None
    # Cine a ieșit și a revenit are un singur interval; cât a stat înăuntru spune totalul.
    arrival = min(start for start, _ in inside)
    departure = max(end for _, end in inside)
    return in_zones, schemas.VisitorStay(arrival=arrival, departure=departure)


def _present(
    phones: Iterable[Phone], zone_id: str | None, moment: datetime
) -> dict[schemas.Audience, int]:
    return estimates.count(
        phone.audience
        for phone in phones
        if any(visit.zone_id == zone_id and visit.includes(moment) for visit in phone.visits)
    )


def _trend(before: schemas.Estimate, now: schemas.Estimate) -> str | None:
    if before.hidden or now.hidden:
        return None
    change = now.people - before.people
    if change == 0 or abs(change) < TREND_FLAT * before.people:
        return "flat"
    return "up" if change > 0 else "down"


@dataclass(frozen=True)
class Snapshot:
    """Tot ce se știe la un moment dat, citit o singură dată pentru mai multe cifre."""

    event_id: str
    clock: Clock
    perimeter_id: str | None
    zones: list[Row]
    phones: list[Phone]
    night: Night
    """Seara implicită; pe fereastra ei se calculează factorii de scalare."""
    gates: list[Gate]
    scaling: list[schemas.ScalingFactor]


def _scaling(
    gates: list[Gate], phones: list[Phone], perimeter_id: str | None, night: Night, now: datetime
) -> list[schemas.ScalingFactor]:
    """Factorii serii date, numărați pe fereastra citirilor ei."""
    return sensors.scaling(gates, phones, perimeter_id, night.opens_at, night.closes_at, now)


async def load_snapshot(
    connection: AsyncConnection, event_id: str, zone_id: str | None = None
) -> Snapshot:
    await require_event(connection, event_id)
    perimeter_id, zones = await _zones(connection, event_id, zone_id)
    clock = await event_clock.current(connection)
    night = await _evening(connection, event_id, None, clock.now)
    phones = await load_phones(connection, event_id, clock)
    gates = await sensors.load_gates(connection, event_id, clock)
    scaling = _scaling(gates, phones, perimeter_id, night, clock.now)
    return Snapshot(event_id, clock, perimeter_id, zones, phones, night, gates, scaling)


async def get_occupancy(
    engine: AsyncEngine, event_id: str, zone_id: str | None = None
) -> schemas.Occupancy:
    async with engine.connect() as connection:
        return occupancy(await load_snapshot(connection, event_id, zone_id))


def occupancy(snapshot: Snapshot) -> schemas.Occupancy:
    clock, phones = snapshot.clock, snapshot.phones
    now, factors = clock.now, sensors.factors(snapshot.scaling)

    def zone_occupancy(zone: Row) -> schemas.ZoneOccupancy:
        people = estimates.breakdown(_present(phones, zone.id, now), factors)
        before = estimates.estimate(_present(phones, zone.id, now - TREND_WINDOW), factors)
        has_load = zone.capacity and not people.total.hidden
        return schemas.ZoneOccupancy.of(
            zone_id=zone.id,
            name=zone.name,
            zone_type=zone.zone_type,
            requires_ticket=zone.requires_ticket,
            stage_name=zone.stage_name,
            capacity=zone.capacity,
            people=people,
            load=round(people.total.people / zone.capacity, 4) if has_load else None,
            trend=_trend(before, people.total),
        )

    departed = estimates.count(
        phone.audience
        for phone in phones
        if any(now - DEPARTED_WINDOW < at <= now for at in phone.departures)
    )
    return schemas.Occupancy(
        event_id=snapshot.event_id,
        as_of=now,
        simulated=_simulated(clock, phones),
        inside=estimates.breakdown(_present(phones, snapshot.perimeter_id, now), factors),
        departed_last_hour=estimates.estimate(departed, factors),
        zones=[zone_occupancy(zone) for zone in snapshot.zones],
    )


async def get_dwell(
    engine: AsyncEngine,
    event_id: str,
    evening: date | None = None,
    zone_id: str | None = None,
    audience: schemas.AudienceScope = "all",
) -> schemas.Dwell:
    async with engine.connect() as connection:
        await require_event(connection, event_id)
        _, zones = await _zones(connection, event_id, zone_id)
        clock = await event_clock.current(connection)
        night = await _evening(connection, event_id, evening, clock.now)
        phones = await load_phones(connection, event_id, clock)

    def zone_dwell(zone: Row) -> schemas.ZoneDwell:
        # Duratele fiecărui telefon care a trecut prin zonă în seara cerută.
        visitors = [
            (phone.audience, times)
            for phone in phones
            if (times := _durations(phone.visits, zone.id, night, clock.now))
        ]
        devices = estimates.count(who for who, _ in visitors)
        if audience == "all":
            hidden = estimates.is_hidden(sum(devices.values()))
        else:
            # Ca la ocupare: din „all” și o parte s-ar afla cealaltă prin scădere.
            hidden = any(estimates.is_hidden(number) for number in devices.values())
        shown = schemas.ZoneDwell.of(
            zone_id=zone.id,
            name=zone.name,
            zone_type=zone.zone_type,
            stage_name=zone.stage_name,
            hidden=hidden,
        )
        if hidden:
            return shown
        chosen = [times for who, times in visitors if audience in ("all", who)]
        durations = [seconds for times in chosen for seconds in times]
        shown.devices, shown.visits = len(chosen), len(durations)
        if durations:
            shown.avg_seconds = estimates.rounded(sum(durations) / len(durations))
            shown.median_seconds = estimates.rounded(median(durations))
        return shown

    return schemas.Dwell(
        event_id=event_id,
        evening=night.evening,
        as_of=clock.now,
        simulated=_simulated(clock, phones),
        audience=audience,
        zones=[zone_dwell(zone) for zone in zones],
    )


async def get_visitor_split(
    engine: AsyncEngine, event_id: str, evening: date | None = None
) -> schemas.VisitorSplit:
    async with engine.connect() as connection:
        await require_event(connection, event_id)
        perimeter_id, _ = await _zones(connection, event_id)
        clock = await event_clock.current(connection)
        night = await _evening(connection, event_id, evening, clock.now)
        tonight = await _evening(connection, event_id, None, clock.now)
        phones = await load_phones(connection, event_id, clock)
        gates = await sensors.load_gates(connection, event_id, clock)
    # Fiecare seară cu factorii ei; `now` este cifra din ocupare, deci cu ai serii implicite.
    asked, current = (
        sensors.factors(_scaling(gates, phones, perimeter_id, row, clock.now))
        for row in (night, tonight)
    )

    def inside(moment: datetime, factors: estimates.Factors = asked) -> schemas.AudienceBreakdown:
        return estimates.breakdown(_present(phones, perimeter_id, moment), factors)

    series = []
    starts_at = night.starts_at
    while starts_at < night.ends_at and starts_at <= clock.now:
        ends_at = min(starts_at + INTERVAL, night.ends_at)
        series.append(
            schemas.SplitInterval(
                starts_at=starts_at, ends_at=ends_at, people=inside(min(ends_at, clock.now))
            )
        )
        starts_at = ends_at
    return schemas.VisitorSplit(
        event_id=event_id,
        evening=night.evening,
        as_of=clock.now,
        simulated=_simulated(clock, phones),
        interval_minutes=int(INTERVAL.total_seconds()) // 60,
        now=inside(clock.now, current),
        series=series,
    )


async def get_sensor_counts(
    engine: AsyncEngine, event_id: str, evening: date | None = None
) -> schemas.SensorCounts:
    async with engine.connect() as connection:
        await require_event(connection, event_id)
        clock = await event_clock.current(connection)
        night = await _evening(connection, event_id, evening, clock.now)
        gates = await sensors.load_gates(connection, event_id, clock)
    return sensors.counts(event_id, clock, night, night.opens_at, gates)


async def get_queues(engine: AsyncEngine, event_id: str) -> schemas.Queues:
    """Cozile de la standuri, din citirile serii implicite."""
    async with engine.connect() as connection:
        await require_event(connection, event_id)
        perimeter_id, zones = await _zones(connection, event_id)
        clock = await event_clock.current(connection)
        night = await _evening(connection, event_id, None, clock.now)
        readings = await queues.load(connection, clock, night.opens_at)
    # Zona unui punct de interes este o zonă sau perimetrul.
    places = {perimeter_id, *(zone.id for zone in zones)}
    return queues.current(event_id, clock, places, readings)


async def get_visitor_stats(
    engine: AsyncEngine, device_id: UUID, event_id: str, evening: date | None = None
) -> schemas.VisitorStats:
    """Statisticile cerute chiar de telefonul respectiv, deci fără pragul de 10."""
    async with engine.connect() as connection:
        virtual = await connection.scalar(select(Device.virtual).where(Device.id == device_id))
        if virtual is None:
            raise not_found("Telefonul")
        await require_event(connection, event_id)
        perimeter_id, zones = await _zones(connection, event_id)
        clock = await event_clock.current(connection)
        night = await _evening(connection, event_id, evening, clock.now)
        phones = await load_phones(connection, event_id, clock, device_id)
    visits = phones[0].visits if phones else []
    current = {visit.zone_id for visit in visits if visit.includes(clock.now)}

    def times(zone_id: str | None) -> list[int]:
        return [estimates.rounded(time) for time in _durations(visits, zone_id, night, clock.now)]

    spent = [(zone, seconds) for zone in zones if (seconds := times(zone.id))]
    by_type: dict[str, int] = {}
    for zone, seconds in spent:
        by_type[zone.zone_type] = by_type.get(zone.zone_type, 0) + sum(seconds)
    zone_ids = {zone.id for zone in zones}
    in_zones, stay = _one_by_one(visits, perimeter_id, zone_ids, night, clock.now)
    return schemas.VisitorStats.of(
        device_id=device_id,
        event_id=event_id,
        evening=night.evening,
        as_of=clock.now,
        simulated=clock.simulated or virtual,
        in_venue=perimeter_id in current,
        current_zone_id=next((zone.id for zone in zones if zone.id in current), None),
        total_seconds=sum(times(perimeter_id)),
        zones=[
            schemas.VisitorZoneTime(
                zone_id=zone.id,
                name=zone.name,
                zone_type=zone.zone_type,
                seconds=sum(seconds),
                visits=len(seconds),
            )
            for zone, seconds in spent
        ],
        by_type=[
            schemas.VisitorTypeTime(zone_type=zone_type, seconds=seconds)
            for zone_type, seconds in by_type.items()
        ],
        visits=in_zones,
        stay=stay,
    )
