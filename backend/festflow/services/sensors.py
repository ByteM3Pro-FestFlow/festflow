"""Trecerile numărate la porți și factorul de scalare care iese din ele.

Citirile nu se adună nicăieri: la fiecare cerere se așază pe ceasul evenimentului și se numără,
la fel ca vizitele. Sunt puține (câteva pe minut), deci și fluxul live le recitește pe toate.

Factorul de scalare (`ScalingFactor` din contract) este raportul dintre intrările numărate la
porți și intrările telefoanelor prin aceleași porți. Cele două surse nu ajung la zi în același
timp: senzorul trimite la sfârșitul intervalului numărat, iar telefonul confirmă o intrare abia
după `CONFIRMATION`, cu ora la care a intrat. De aceea amândouă se numără până la același
moment, ultimul pe care îl acoperă și una, și cealaltă; altfel raportul ar sări la fiecare citire.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Row, func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from festflow import schemas
from festflow.models import Sensor, SensorReading, Zone
from festflow.services import estimates
from festflow.services.clock import Clock
from festflow.services.estimates import Factors
from festflow.services.visits import CONFIRMATION, Phone

# Atâtea secunde reale fără nicio citire primită și senzorul apare „fără date”.
SILENCE_SECONDS = 60
RECENT = timedelta(minutes=5)
# Un telefon de la marginea unei zone iese și reintră după GPS, fără să treacă prin poartă, iar
# senzorul nu îl numără a doua oară. În simulare, jumătate dintre reintrări vin în cel mult două
# minute; cine iese cu adevărat și se întoarce lipsește mai mult de atât.
REENTRY = timedelta(minutes=10)
# O citire `unknown` se împarte egal între intrări și ieșiri.
ENTERING = {"in": 1.0, "unknown": 0.5, "out": 0.0}


@dataclass(frozen=True)
class Reading:
    """Trecerile dintr-un interval, `(start, end]` pe ceasul evenimentului."""

    start: datetime
    end: datetime
    count: int
    direction: str

    def entering(self, start: datetime, end: datetime) -> float:
        """Intrările care cad în `[start, end]`, socotind trecerile întinse egal pe interval."""
        entered = self.count * ENTERING[self.direction]
        if self.end <= self.start:
            # Cu ceasul oprit, intervalul unui senzor real se strânge într-o singură clipă.
            return entered if start < self.end <= end else 0.0
        overlap = min(self.end, end) - max(self.start, start)
        return entered * max(overlap / (self.end - self.start), 0.0)


@dataclass(frozen=True)
class Gate:
    """Un senzor, cu poarta lui și cu citirile de până acum, în ordinea momentului măsurat."""

    sensor: Row
    readings: list[Reading]
    virtual: bool
    """Din ultima citire primită; până la prima, din hartă."""
    last_received: datetime | None
    """Ora reală la care serverul a primit ultima citire, oricare ar fi momentul ei."""

    @property
    def counts_visitors(self) -> bool:
        return self.sensor.access == "public"


async def load_gates(connection: AsyncConnection, event_id: str, clock: Clock) -> list[Gate]:
    """Senzorii evenimentului, în ordinea din hartă."""
    sensors = (
        await connection.execute(
            select(
                Sensor.id, Sensor.name, Sensor.gate_id, Sensor.zone_id, Sensor.virtual,
                Sensor.access,
                func.ST_Y(Sensor.location).label("lat"),
                func.ST_X(Sensor.location).label("lon"),
                func.coalesce(Zone.requires_ticket, False).label("requires_ticket"),
            )  # fmt: skip
            .join(Zone, Zone.id == Sensor.zone_id)
            .where(Sensor.event_id == event_id)
            .order_by(Sensor.map_order)
        )
    ).all()
    rows = await connection.execute(
        select(
            SensorReading.sensor_id, SensorReading.measured_at, SensorReading.time_basis,
            SensorReading.window_seconds, SensorReading.count, SensorReading.direction,
            SensorReading.virtual, SensorReading.received_at,
        )  # fmt: skip
        .where(SensorReading.sensor_id.in_([sensor.id for sensor in sensors]))
        .order_by(SensorReading.received_at, SensorReading.measured_at)
    )
    readings: dict[str, list[Reading]] = {sensor.id: [] for sensor in sensors}
    latest: dict[str, Row] = {}
    for row in rows:
        latest[row.sensor_id] = row
        end = clock.to_event(row.measured_at, row.time_basis)
        # Ca la telefoane: un moment din viitor nu spune nimic despre acum.
        if end > clock.now:
            continue
        window = timedelta(seconds=row.window_seconds)
        start = clock.to_event(row.measured_at - window, row.time_basis)
        readings[row.sensor_id].append(Reading(min(start, end), end, row.count, row.direction))
    return [
        Gate(
            sensor=sensor,
            readings=sorted(readings[sensor.id], key=lambda reading: reading.end),
            virtual=latest[sensor.id].virtual if sensor.id in latest else sensor.virtual,
            last_received=latest[sensor.id].received_at if sensor.id in latest else None,
        )
        for sensor in sensors
    ]


def _judged_at(clock: Clock) -> datetime:
    """Ora reală față de care se măsoară tăcerea: acum sau, în pauză, clipa în care a început.

    Cât simularea stă, senzorii virtuali nu au ce trimite; starea lor rămâne cea de la oprire.
    """
    paused_since = None
    for anchor in reversed(clock.anchors):
        if anchor.running:
            break
        paused_since = anchor.wall
    return paused_since or clock.wall_now


def version(gates: Iterable[Gate]) -> tuple:
    """Se schimbă la orice citire nouă, chiar și una cu zero treceri."""
    return tuple((len(gate.readings), gate.last_received) for gate in gates)


def counts(
    event_id: str, clock: Clock, night: Row, opens_at: datetime, gates: list[Gate]
) -> schemas.SensorCounts:
    """Contoarele unei seri. Seara unui senzor începe la `opens_at`, când s-a încheiat cea
    dinainte: porțile se deschid înaintea primului concert, iar trecerile de atunci sunt ale ei.
    """
    silent_before = _judged_at(clock) - timedelta(seconds=SILENCE_SECONDS)

    def count(gate: Gate) -> schemas.SensorCount:
        sensor = gate.sensor
        heard = gate.last_received is not None and gate.last_received >= silent_before
        tonight = [
            reading for reading in gate.readings if opens_at < reading.end <= night.ends_at
        ]
        shown = schemas.SensorCount.of(
            sensor_id=sensor.id,
            name=sensor.name,
            gate_id=sensor.gate_id,
            zone_id=sensor.zone_id,
            access=sensor.access,
            location=schemas.Coordinates(lat=sensor.lat, lon=sensor.lon),
            virtual=gate.virtual,
            status="ok" if heard else "no_data",
            last_reading_at=gate.readings[-1].end if gate.readings else None,
        )
        if not tonight:
            return shown
        shown.total = sum(reading.count for reading in tonight)
        # Un senzor care a trimis și sensul, și semnale de viață `unknown` are tot sens.
        if any(reading.direction != "unknown" for reading in tonight):
            shown.total_in = sum(r.count for r in tonight if r.direction == "in")
            shown.total_out = sum(r.count for r in tonight if r.direction == "out")
        if heard:
            # Ultimele 5 minute ale unui senzor care tace nu se cunosc; zero ar fi o afirmație.
            recent = clock.now - RECENT
            shown.last_5m = sum(reading.count for reading in tonight if reading.end > recent)
        return shown

    return schemas.SensorCounts(
        event_id=event_id,
        evening=night.evening,
        as_of=clock.now,
        simulated=any(gate.virtual for gate in gates),
        sensors=[count(gate) for gate in gates],
    )


# --- Factorul de scalare ---


def _reference(gates: list[Gate], start: datetime, end: datetime) -> tuple[float, datetime] | None:
    """Intrările numărate la porțile date de la `start` și momentul până la care sunt numărate.

    Momentul este cel mai devreme dintre `end` și ultima citire a fiecărei porți care a trimis
    ceva: dincolo de el, o poartă nu a spus încă nimic. `None` dacă nu a trimis niciuna.
    """
    heard = [gate for gate in gates if gate.readings and gate.readings[-1].end > start]
    if not heard:
        return None
    until = min(end, *(gate.readings[-1].end for gate in heard))
    entered = sum(reading.entering(start, until) for gate in heard for reading in gate.readings)
    return entered, until


def _entries(
    phones: Iterable[Phone], audience: schemas.Audience, zone_ids: set[str | None],
    start: datetime, end: datetime,
) -> tuple[int, int]:  # fmt: skip
    """Intrările telefoanelor unui public în zonele date, în `[start, end]`, și câte telefoane sunt.

    O vizită începută la mai puțin de `REENTRY` de la ieșirea din aceeași zonă nu este o intrare.
    """
    each = []
    for phone in phones:
        if phone.audience != audience:
            continue
        entries = 0
        left: dict[str, datetime] = {}
        for visit in sorted(phone.visits, key=lambda visit: visit.start):
            if visit.zone_id not in zone_ids:
                continue
            returned = visit.zone_id in left and visit.start - left[visit.zone_id] < REENTRY
            entries += start <= visit.start <= end and not returned
            left[visit.zone_id] = visit.end or visit.start
        if entries:
            each.append(entries)
    return sum(each), len(each)


def _factor(
    audience: schemas.Audience, reference: float | None, entries: int, devices: int
) -> schemas.ScalingFactor:
    sample = schemas.Count(hidden=True)
    if not estimates.is_hidden(devices):
        sample = schemas.Count(hidden=False, value=entries)
    # Sub pragul de telefoane nu se dă factor: ar fi doar zgomot (un telefon la 300 de treceri),
    # iar din factor și din reper s-ar afla eșantionul ascuns.
    if reference is None or devices < estimates.MIN_GROUP:
        return schemas.ScalingFactor(audience=audience, factor=1, basis="none", sample_entries=sample)
    return schemas.ScalingFactor(
        audience=audience,
        factor=max(1.0, round(reference / entries, 4)),
        basis="sensors",
        reference_count=estimates.rounded(reference),
        sample_entries=sample,
    )


def scaling(
    gates: list[Gate], phones: list[Phone], perimeter_id: str | None,
    opens_at: datetime, closes_at: datetime, now: datetime,
) -> list[schemas.ScalingFactor]:  # fmt: skip
    """Factorii unei seri, după ce se știe la `now`; întâi `ticket`, de care depinde `promenade`."""
    # O intrare de după acest moment poate să nu fi fost încă anunțată de telefon.
    end = min(now - CONFIRMATION, closes_at)
    visitors = [gate for gate in gates if gate.counts_visitors]
    ticketed = [gate for gate in visitors if gate.sensor.requires_ticket]
    others = [gate for gate in visitors if not gate.sensor.requires_ticket]

    counted = _reference(ticketed, opens_at, end)
    zones = {gate.sensor.zone_id for gate in ticketed if gate.readings}
    entries = _entries(phones, "ticket", zones, opens_at, counted[1] if counted else end)
    ticket = _factor("ticket", counted and counted[0], *entries)

    counted = _reference(others, opens_at, end)
    until = counted[1] if counted else end
    reference = None
    if counted:
        with_ticket, devices = _entries(phones, "ticket", {perimeter_id}, opens_at, until)
        # Un grup sub prag nu se scade: s-ar afla din reper, iar porțile se văd oricum.
        known = with_ticket * ticket.factor if devices >= estimates.MIN_GROUP else 0.0
        reference = max(counted[0] - known, 0.0)
    entries = _entries(phones, "promenade", {perimeter_id}, opens_at, until)
    return [ticket, _factor("promenade", reference, *entries)]


def factors(scales: Iterable[schemas.ScalingFactor]) -> Factors:
    return {scale.audience: scale.factor for scale in scales}
