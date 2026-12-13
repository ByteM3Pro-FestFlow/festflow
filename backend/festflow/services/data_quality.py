"""Calitatea datelor (`DataQuality` din contract): prospețimea, eșantionul, factorii, senzorii.

Nimic nu se calculează a doua oară: factorii sunt cei din `Snapshot.scaling`, starea senzorilor
este cea din `sensors.counts`, iar telefoanele înăuntru sunt cele din ocupare.

Regulile:
- Telefoanele unui eveniment sunt cele cu bilet sau preferințe la el ori cu o trecere printr-una
  dintre zonele lui. Evenimentele de locație nu poartă festivalul, iar un `location` sau un
  `approach` nu are zonă.
- Un moment care cade pe ceasul evenimentului după `now` cu mai mult de o secundă (rotunjirea
  lui `now`) este în viitor și nu se numără nicăieri: nici la `last_event_at`, nici la prospețime,
  nici la telefoanele active. Telefonul rămâne cu ultimul lui moment care nu este în viitor, dacă
  are unul; după mutarea înapoi a ceasului, acesta poate fi trimis înaintea unuia din viitor.
  Până la o secundă, momentul este „acum”.
- Un telefon este activ dacă ultimul lui eveniment de locație, de orice tip, are cel mult
  5 minute pe ceasul evenimentului: unul de acum exact 5 minute este activ, unul de acum
  5 minute și o secundă nu.
- `last_event_at` este cel mai recent dintre aceste ultime evenimente, pe ceasul evenimentului.
- Regula perechii: cât ocuparea ascunde publicurile dinăuntru (unul are 1–9 telefoane),
  `active_devices` se ascunde și el, fiindcă `devices_inside` minus telefoanele active ar putea
  fi chiar acel public. Eșantioanele factorilor se ascund după aceeași regulă în `sensors.scaling`.
- `simulated` urmează regula ocupării (ceas simulat sau un telefon virtual) și pe cea a
  contoarelor (un senzor virtual), fiindcă răspunsul vorbește despre amândouă. Regula viitorului
  nu îl schimbă: un telefon virtual al cărui ultim moment `wall` este în viitor contează și el.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, Select, column, exists, or_, select, true, values
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from sqlalchemy.orm import aliased

from festflow import schemas
from festflow.models import Device, LocationEvent, Preference, Ticket, Zone
from festflow.services import estimates, figures, sensors
from festflow.services.clock import Clock
from festflow.services.visits import latest_event

ACTIVE = timedelta(minutes=5)
# Un moment `wall` de până la `wall_now` poate cădea cu o fracțiune de secundă după `now`, care
# este rotunjit în jos la secundă. Până la atât, momentul este „acum”; mai departe, este viitor.
TOLERANCE = timedelta(seconds=1)
MICROSECOND = timedelta(microseconds=1)
BEGINNING = datetime.min.replace(tzinfo=UTC)


def _last_wall(clock: Clock, start: datetime, end: datetime, limit: datetime) -> datetime | None:
    """Cea mai târzie oră reală din `[start, end]` care cade pe ceasul evenimentului cel mult la
    `limit`. Intervalul ține de o singură ancoră, deci ceasul crește (sau stă) în el."""
    if clock.to_event(end, "wall") <= limit:
        return end
    if clock.to_event(start, "wall") > limit:
        return None
    while end - start > MICROSECOND:
        middle = start + (end - start) // 2
        if clock.to_event(middle, "wall") <= limit:
            start = middle
        else:
            end = middle
    return start


def _walls_until(clock: Clock, limit: datetime) -> list[tuple[datetime, datetime]]:
    """Intervalele `[start, end]` de ore reale, câte unul pe ancoră, ale căror momente cad pe
    ceasul evenimentului cel mult la `limit`.

    Cu ceasul mutat înapoi, ordinea orelor reale nu mai este cea de pe ceasul evenimentului, deci
    ultimul moment bun se caută în fiecare interval, nu doar în cel mai recent.
    """
    starts = [anchor.wall for anchor in clock.anchors]
    ends = [*(wall - MICROSECOND for wall in starts), clock.wall_now]
    # Înainte de prima ancoră, ceasul era cel real.
    spans = [(BEGINNING, min(ends[0], limit))]
    for start, end in zip(starts, ends[1:], strict=True):
        last = _last_wall(clock, start, min(end, clock.wall_now), limit) if start <= end else None
        if last is not None:
            spans.append((start, last))
    return [(start, end) for start, end in spans if start <= end]


def _latest_within(devices: set[UUID], spans: list[tuple[datetime, datetime]]) -> Select:
    """Ultimul eveniment `wall` al fiecărui telefon dat, în fiecare interval de ore reale."""
    bounds = values(
        column("start", DateTime(timezone=True)), column("end", DateTime(timezone=True)),
        name="bounds",
    ).data(spans)  # fmt: skip
    event = aliased(LocationEvent)
    latest = (
        select(event.occurred_at)
        .where(
            event.device_id == Device.id,
            event.time_basis == "wall",
            event.occurred_at >= bounds.c.start,
            event.occurred_at <= bounds.c.end,
        )
        .order_by(event.occurred_at.desc())
        .limit(1)
        .lateral("latest")
    )
    return (
        select(Device.id.label("device_id"), latest.c.occurred_at)
        .select_from(Device)
        .join(bounds, true())
        .join(latest, true())
        .where(Device.id.in_(devices))
    )


async def _last_signals(
    connection: AsyncConnection, event_id: str, clock: Clock
) -> tuple[dict[UUID, datetime], bool]:
    """Ultimul moment al fiecărui telefon al evenimentului care nu este în viitorul ceasului, pe
    ceasul evenimentului, și dacă vreun telefon al evenimentului este virtual."""
    belongs = or_(
        exists().where(Ticket.device_id == Device.id, Ticket.event_id == event_id),
        exists().where(Preference.device_id == Device.id, Preference.event_id == event_id),
        exists().where(
            LocationEvent.device_id == Device.id,
            LocationEvent.zone_id == Zone.id,
            Zone.event_id == event_id,
        ),
    )
    query = latest_event(clock, where=lambda _: true()).add_columns(Device.virtual).where(belongs)
    limit = clock.now + TOLERANCE
    last: dict[UUID, datetime] = {}
    virtual = False
    # Telefoanele al căror ultim moment `wall` cade în viitor: pot avea unul mai vechi, bun.
    ahead: set[UUID] = set()

    def keep(device_id: UUID, moment: datetime, time_basis: str) -> None:
        seen = clock.to_event(moment, time_basis)
        if seen > limit:
            ahead.add(device_id)
            return
        seen = min(seen, clock.now)
        last[device_id] = max(seen, last.get(device_id, seen))

    for row in await connection.execute(query):
        virtual = virtual or row.virtual
        keep(row.device_id, row.occurred_at, row.time_basis)
    if ahead:
        for row in await connection.execute(_latest_within(ahead, _walls_until(clock, limit))):
            keep(row.device_id, row.occurred_at, "wall")
    return last, virtual


def _health(sensor: schemas.SensorCount) -> schemas.SensorHealth:
    return schemas.SensorHealth.of(
        sensor_id=sensor.sensor_id,
        status=sensor.status,
        virtual=sensor.virtual,
        last_reading_at=sensor.last_reading_at,
    )


async def get_data_quality(engine: AsyncEngine, event_id: str) -> schemas.DataQuality:
    async with engine.connect() as connection:
        snapshot = await figures.load_snapshot(connection, event_id)
        last, virtual = await _last_signals(connection, event_id, snapshot.clock)
    clock, night = snapshot.clock, snapshot.night
    now = clock.now
    inside = figures._present(snapshot.phones, snapshot.perimeter_id, now)
    counted = sensors.counts(event_id, clock, night, night.opens_at, snapshot.gates)
    last_event_at = max(last.values(), default=None)
    active = sum(now - seen <= ACTIVE for seen in last.values())
    # Regula perechii din ocupare: cât un public dinăuntru are 1–9 telefoane, din
    # `devices_inside` minus telefoanele active ar putea ieși chiar acel public.
    paired = any(map(estimates.is_hidden, inside.values()))
    return schemas.DataQuality.of(
        event_id=event_id,
        as_of=now,
        simulated=figures._simulated(clock, snapshot.phones) or virtual or counted.simulated,
        min_group_size=estimates.MIN_GROUP,
        last_event_at=last_event_at,
        freshness_seconds=last_event_at and int((now - last_event_at).total_seconds()),
        sample=schemas.SampleSize(
            active_devices=schemas.Count(hidden=True) if paired else estimates.small_count(active),
            devices_inside=estimates.small_count(sum(inside.values())),
        ),
        scaling=snapshot.scaling,
        sensors=[_health(sensor) for sensor in counted.sensors],
    )
