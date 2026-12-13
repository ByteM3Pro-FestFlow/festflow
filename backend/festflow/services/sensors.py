"""Trecerile numărate la porți și factorul de scalare care iese din ele.

Citirile nu se adună nicăieri: la fiecare cerere se așază pe ceasul evenimentului și se numără,
la fel ca vizitele. Sunt puține (câteva pe minut), deci și fluxul live le recitește pe toate.

Factorul de scalare (`ScalingFactor` din contract) este raportul dintre intrările numărate la
porți și intrările telefoanelor prin aceleași porți. Cele două surse nu ajung la zi în același
timp: senzorul trimite la sfârșitul intervalului numărat, iar telefonul confirmă o intrare abia
după `CONFIRMATION`, cu ora la care a intrat. De aceea amândouă se numără până la același
moment, ultimul pe care îl acoperă și una, și cealaltă; altfel raportul ar sări la fiecare citire.

O citire ține de seara pe care regula serii implicite o alege la momentul ei, adică la sfârșitul
intervalului numărat (contracts/README.md, „Seara implicită”): seara `2025-07-12` adună citirile
de la 12:00 pe 12 iulie până la 12:00 pe 13 iulie, ora locală, inclusiv cele dinainte de primul
concert și cele de după 06:00. Fereastra `[opens_at, closes_at)` vine din `figures.windows`; o
citire exact la trecere ține de seara nouă. Totalurile și ambele părți ale factorului de scalare
(reperul de la porți și eșantionul din telefoane) se numără pe aceeași fereastră. O citire care
ține de seară se numără întreagă, chiar dacă intervalul ei a început înaintea ferestrei.

Regula perechii, pentru `sample_entries` și `reference_count` (factorul și `basis` nu se schimbă,
deci nici vreo cifră în oameni):
- Când cele două publicuri se numără separat și unul are 1–9 telefoane în eșantion sau 1–9
  telefoane în perimetru la `now` (cele pe care ocuparea le ascunde), ambele eșantioane se
  ascund: din `devices_inside` minus eșantionul unui public ar ieși celălalt. Un public cu zero
  telefoane nu ascunde nimic. Cu factorul comun, din toate telefoanele, eșantionul este al
  tuturor și regula nu se aplică.
- Un factor `sensors` al cărui eșantion s-a ascuns astfel nu are `reference_count`: din reper și
  factor ar ieși eșantionul.
"""

import json
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path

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
# „Ultimele 5 minute”: pe ceasul evenimentului pentru citirile `event`, reale pentru cele `wall`.
RECENT = timedelta(minutes=5)
AUDIENCES: tuple[schemas.Audience, ...] = ("ticket", "promenade")
# Un telefon de la marginea unei zone iese și reintră după GPS, fără să treacă prin poartă, iar
# senzorul nu îl numără a doua oară. În simulare, jumătate dintre reintrări vin în cel mult două
# minute; cine iese cu adevărat și se întoarce lipsește mai mult de atât.
REENTRY = timedelta(minutes=10)
# O citire `unknown` se împarte egal între intrări și ieșiri.
ENTERING = {"in": 1.0, "unknown": 0.5, "out": 0.0}
# Înaintea oricărei citiri: o citire a serii se numără întreagă, oricând a început intervalul ei.
BEGINNING = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True)
class Reading:
    """Trecerile dintr-un interval, `(start, end]` pe ceasul evenimentului."""

    start: datetime
    end: datetime
    count: int
    direction: str
    wall: bool
    """Citirea vine pe ceasul real, deci de la un senzor real."""
    received_at: datetime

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
    def access(self) -> str:
        # Harta are ultimul cuvânt: o coloană rămasă în urmă nu trebuie să bage personalul în reper.
        return "staff" if self.sensor.gate_id in _staff_gates() else self.sensor.access

    @property
    def counts_visitors(self) -> bool:
        return self.access == "public"


@cache
def _staff_gates() -> frozenset[str]:
    """Porțile personalului din harta demo (`access: staff`)."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    gates = (feature["properties"] for feature in demo_map["features"])
    return frozenset(
        gate["id"] for gate in gates if gate["kind"] == "gate" and gate.get("access") == "staff"
    )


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
        readings[row.sensor_id].append(
            Reading(
                min(start, end), end, row.count, row.direction,
                wall=row.time_basis == "wall", received_at=row.received_at,
            )  # fmt: skip
        )
    return [
        Gate(
            sensor=sensor,
            readings=sorted(readings[sensor.id], key=lambda reading: reading.end),
            virtual=latest[sensor.id].virtual if sensor.id in latest else sensor.virtual,
            last_received=latest[sensor.id].received_at if sensor.id in latest else None,
        )
        for sensor in sensors
    ]


def silence(clock: Clock, since: datetime) -> float:
    """Secundele reale trecute de la `since`, fără cele în care simularea a stat.

    Cât simularea stă, senzorii virtuali nu au ce trimite: starea lor rămâne cea de la oprire,
    iar la pornire nu apar toți „fără date” până la prima citire.
    """
    walls = [anchor.wall for anchor in clock.anchors]
    # Înainte de prima ancoră, ceasul era cel real, deci mergea.
    spans = zip([since, *walls], [*walls, clock.wall_now], [True, *(a.running for a in clock.anchors)])
    return sum(
        max((min(end, clock.wall_now) - max(start, since)).total_seconds(), 0.0)
        for start, end, running in spans
        if running
    )


def version(gates: Iterable[Gate]) -> tuple:
    """Se schimbă la orice citire nouă, chiar și una cu zero treceri."""
    return tuple((len(gate.readings), gate.last_received) for gate in gates)


def counts(
    event_id: str, clock: Clock, night: Row, opens_at: datetime, gates: list[Gate]
) -> schemas.SensorCounts:
    """Contoarele unei seri: citirile cu momentul în `[opens_at, night.closes_at)`.

    `opens_at` este momentul în care seara implicită trece la această seară (12:00 ora locală
    după ce s-a încheiat cea dinainte), iar `night.closes_at` cel în care trece la următoarea.
    """

    def count(gate: Gate) -> schemas.SensorCount:
        sensor = gate.sensor
        heard = (
            gate.last_received is not None
            and silence(clock, gate.last_received) <= SILENCE_SECONDS
        )
        tonight = [
            reading for reading in gate.readings if opens_at <= reading.end < night.closes_at
        ]
        shown = schemas.SensorCount.of(
            sensor_id=sensor.id,
            name=sensor.name,
            gate_id=sensor.gate_id,
            zone_id=sensor.zone_id,
            access=gate.access,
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
            # La viteza 72, 5 minute de eveniment sunt 4 secunde reale: omul care trece prin fața
            # senzorului real ar dispărea imediat. Citirile `wall` se numără deci după ora reală
            # la care au sosit; cele `event`, pe ceasul evenimentului.
            recent, recently_received = clock.now - RECENT, clock.wall_now - RECENT
            shown.last_5m = sum(
                reading.count
                for reading in tonight
                if (reading.received_at > recently_received if reading.wall else reading.end > recent)
            )
        return shown

    return schemas.SensorCounts(
        event_id=event_id,
        evening=night.evening,
        as_of=clock.now,
        simulated=any(gate.virtual for gate in gates),
        sensors=[count(gate) for gate in gates],
    )


# --- Factorul de scalare ---


def _reference(
    gates: list[Gate], opens_at: datetime, closes_at: datetime, end: datetime
) -> tuple[float, datetime] | None:
    """Intrările numărate la porțile date în citirile serii și momentul până la care sunt numărate.

    Citirile serii sunt cele cu momentul în `[opens_at, closes_at)`, ca la `counts`. Momentul
    este cel mai devreme dintre `end` și ultima citire a fiecărei porți: dincolo de el, o poartă
    nu a spus încă nimic. O poartă care tace de la un moment încolo oprește deci numărătoarea
    acolo, pentru toate, iar factorul rămâne cel de atunci, nu unul strâmb. O citire care trece de
    acest moment se numără doar pentru partea de dinaintea lui.

    `None` dacă vreo poartă nu a trimis nimic în seara aceasta: telefoanele intrate pe la ea ar
    rămâne în eșantion fără să fie în reper, iar factorul ar ieși prea mic.
    """
    tonight = [
        [reading for reading in gate.readings if opens_at <= reading.end < closes_at]
        for gate in gates
    ]
    if not gates or not all(tonight):
        return None
    until = min(end, *(gate.readings[-1].end for gate in gates))
    entered = sum(
        reading.entering(BEGINNING, until) for readings in tonight for reading in readings
    )
    return entered, until


def _entries(
    phones: Iterable[Phone], audiences: Collection[schemas.Audience], zone_ids: set[str | None],
    start: datetime, end: datetime, closes_at: datetime,
) -> tuple[int, int]:  # fmt: skip
    """Intrările telefoanelor din publicurile date în zonele date, în `[start, end]` și înainte
    de `closes_at`, și câte telefoane sunt.

    O intrare exact la `closes_at` ține de seara următoare, ca o citire de la poartă în același
    moment. O vizită începută la mai puțin de `REENTRY` de la ieșirea din aceeași zonă nu este o
    intrare.
    """
    each = []
    for phone in phones:
        if phone.audience not in audiences:
            continue
        entries = 0
        left: dict[str, datetime] = {}
        for visit in sorted(phone.visits, key=lambda visit: visit.start):
            if visit.zone_id not in zone_ids:
                continue
            returned = visit.zone_id in left and visit.start - left[visit.zone_id] < REENTRY
            entries += start <= visit.start <= end and visit.start < closes_at and not returned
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
    """Factorii unei seri, după ce se știe la `now`; întâi `ticket`, de care depinde `promenade`.

    Reperul și eșantionul se numără pe aceeași fereastră, `[opens_at, closes_at)`: citirile
    porților după momentul lor, intrările telefoanelor după ora la care au intrat.
    """
    # O intrare de după acest moment poate să nu fi fost încă anunțată de telefon.
    end = min(now - CONFIRMATION, closes_at)
    visitors = [gate for gate in gates if gate.counts_visitors]
    ticketed = [gate for gate in visitors if gate.sensor.requires_ticket]
    others = [gate for gate in visitors if not gate.sensor.requires_ticket]

    counted = _reference(ticketed, opens_at, closes_at, end)
    zones = {gate.sensor.zone_id for gate in ticketed}
    sampled = _entries(
        phones, ["ticket"], zones, opens_at, counted[1] if counted else end, closes_at
    )
    ticket = _factor("ticket", counted and counted[0], *sampled)

    counted = _reference(others, opens_at, closes_at, end)
    until = counted[1] if counted else end
    if counted and ticket.basis == "none":
        # Fără factorul `ticket`, oamenii cu bilet nu se pot scădea din intrările în complex:
        # promenada i-ar primi pe toți cei cu bilet și fără aplicație. Cele două publicuri iau
        # atunci același factor, din toate intrările în complex și din toate telefoanele intrate.
        # Totalul rămâne cel numărat la porți; împărțirea presupune aceeași pondere a aplicației.
        entries = _entries(phones, AUDIENCES, {perimeter_id}, opens_at, until, closes_at)
        return [_factor(audience, counted[0], *entries) for audience in AUDIENCES]
    reference = None
    if counted:
        with_ticket, devices = _entries(
            phones, ["ticket"], {perimeter_id}, opens_at, until, closes_at
        )
        # Un grup sub prag nu se scade: s-ar afla din reper, iar porțile se văd oricum.
        known = with_ticket * ticket.factor if devices >= estimates.MIN_GROUP else 0.0
        reference = max(counted[0] - known, 0.0)
    entries = _entries(phones, ["promenade"], {perimeter_id}, opens_at, until, closes_at)
    promenade = _factor("promenade", reference, *entries)
    inside = _inside(phones, perimeter_id, now)
    # Regula perechii, ca la `estimates.breakdown`: din `devices_inside` minus eșantionul unui
    # public ar ieși celălalt public, iar un eșantion ascuns s-ar afla din reper și factor.
    if any(map(estimates.is_hidden, (sampled[1], entries[1], *inside.values()))):
        return [_without_sample(ticket), _without_sample(promenade)]
    return [ticket, promenade]


def _inside(
    phones: Iterable[Phone], perimeter_id: str | None, now: datetime
) -> dict[schemas.Audience, int]:
    """Telefoanele din perimetru la `now`, pe public, ca la ocupare (`figures._present`)."""
    return estimates.count(
        phone.audience
        for phone in phones
        if any(visit.zone_id == perimeter_id and visit.includes(now) for visit in phone.visits)
    )


def _without_sample(scale: schemas.ScalingFactor) -> schemas.ScalingFactor:
    """Același factor, fără eșantion și fără reper: din reper și factor ar ieși eșantionul."""
    return schemas.ScalingFactor(
        audience=scale.audience,
        factor=scale.factor,
        basis=scale.basis,
        sample_entries=schemas.Count(hidden=True),
    )


def factors(scales: Iterable[schemas.ScalingFactor]) -> Factors:
    return {scale.audience: scale.factor for scale in scales}
