"""Calitatea datelor (`DataQuality` din contract): prospețimea, eșantionul, factorii, senzorii.

Nimic nu se calculează a doua oară: factorii sunt cei din `Snapshot.scaling`, starea senzorilor
este cea din `sensors.counts`, iar telefoanele înăuntru sunt cele din ocupare.

Regulile:
- Telefoanele unui eveniment sunt cele cu bilet sau preferințe la el ori cu o trecere printr-una
  dintre zonele lui. Evenimentele de locație nu poartă festivalul, iar un `location` sau un
  `approach` nu are zonă.
- Un telefon este activ dacă ultimul lui eveniment de locație, de orice tip, are cel mult
  5 minute pe ceasul evenimentului: unul de acum exact 5 minute este activ, unul de acum
  5 minute și o secundă nu.
- `last_event_at` este cel mai recent dintre aceste ultime evenimente, pe ceasul evenimentului;
  un moment din viitorul ceasului nu spune nimic despre acum, deci nu se numără.
- `simulated` urmează regula ocupării (ceas simulat sau un telefon virtual) și pe cea a
  contoarelor (un senzor virtual), fiindcă răspunsul vorbește despre amândouă.
"""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import exists, or_, true
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.models import Device, LocationEvent, Preference, Ticket, Zone
from festflow.services import estimates, figures, sensors
from festflow.services.clock import Clock
from festflow.services.visits import latest_event

ACTIVE = timedelta(minutes=5)


async def _last_signals(
    connection: AsyncConnection, event_id: str, clock: Clock
) -> dict[UUID, tuple[datetime, bool]]:
    """Ultimul eveniment de locație al fiecărui telefon al evenimentului, pe ceasul lui, și dacă
    telefonul este virtual."""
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
    last: dict[UUID, tuple[datetime, bool]] = {}
    for row in await connection.execute(query):
        # Un moment `wall` de până la `wall_now` poate cădea cu o fracțiune de secundă după `now`,
        # care este rotunjit în jos la secundă.
        seen = min(clock.to_event(row.occurred_at, row.time_basis), clock.now)
        if row.device_id in last:
            seen = max(seen, last[row.device_id][0])
        last[row.device_id] = (seen, row.virtual)
    return last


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
        last = await _last_signals(connection, event_id, snapshot.clock)
    clock, night = snapshot.clock, snapshot.night
    now = clock.now
    inside = figures._present(snapshot.phones, snapshot.perimeter_id, now)
    counted = sensors.counts(event_id, clock, night, night.opens_at, snapshot.gates)
    last_event_at = max((seen for seen, _ in last.values()), default=None)
    return schemas.DataQuality.of(
        event_id=event_id,
        as_of=now,
        simulated=(
            figures._simulated(clock, snapshot.phones)
            or any(virtual for _, virtual in last.values())
            or counted.simulated
        ),
        min_group_size=estimates.MIN_GROUP,
        last_event_at=last_event_at,
        freshness_seconds=last_event_at and int((now - last_event_at).total_seconds()),
        sample=schemas.SampleSize(
            active_devices=estimates.small_count(
                sum(now - seen <= ACTIVE for seen, _ in last.values())
            ),
            devices_inside=estimates.small_count(sum(inside.values())),
        ),
        scaling=snapshot.scaling,
        sensors=[_health(sensor) for sensor in counted.sensors],
    )
