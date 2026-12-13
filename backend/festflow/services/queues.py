"""Cozile de la standuri: coada de acum pe fiecare punct de interes, nivelul și tendința ei.

Citirile vin de la senzorii de coadă (`POST /v1/queue-readings`) și nu se adună nicăieri: la
fiecare cerere se așază pe ceasul evenimentului și se citește ultima. Sunt numărători într-un
punct, ca la porți: exacte, fără identitate, deci nu trec prin pragul de 10 persoane.

Regulile, cu cele pe care contractul le lasă deschise:

- Contează doar citirile serii implicite, de la momentul în care regula a trecut la ea (12:00
  ora locală după ce s-a încheiat seara dinainte, inclusiv; pentru prima seară, de la început)
  până acum (contracts/README.md, „Seara implicită”, și `figures.windows`). Seara implicită nu
  se închide înainte de acum, deci nu are nevoie de o margine de sus. O citire cu momentul în
  viitor nu spune nimic despre acum și se sare, ca la porți.
- Ultima citire este cea cu momentul cel mai târziu; la momente egale, cea primită ultima.
- `level` iese din așteptarea estimată, când ultima citire o are: sub 3 minute `free`, sub 8
  minute `moderate`, altfel `busy`. Fără ea, din oameni: 0–3 `free`, 4–10 `moderate`, peste 10
  `busy`.
- `trend` compară ultima citire cu cea mai apropiată de momentul cu 5 minute mai devreme, dintre
  cele strict mai vechi decât ultima cu cel mult 10 minute. La distanțe egale se ia cea mai
  nouă. O diferență de cel mult un om este `steady`; la fel când nu există citire mai veche.
- `status` este `ok` cât ultima citire are cel mult 5 minute pe ceasul evenimentului (la exact
  5 minute este încă `ok`) sau a fost primită de server cu mai puțin de 15 secunde reale în
  urmă. A doua parte ține cozile la zi când seara rulează repede: la viteza 720, 5 minute de
  eveniment trec în mai puțin de jumătate de secundă reală, iar simulatorul trimite cel mult o
  cerere pe secundă. Secundele reale se numără ca la porți, după ora primirii (`received_at`)
  și fără timpul cât simularea a stat: în pauză nu se mișcă nici ceasul evenimentului, deci
  starea rămâne cea de la oprire. Altfel `status` este `no_data`; cifrele rămân ultimele
  cunoscute, fiindcă schema le cere, iar clientul nu le arată ca stare de acum.
- Toate minutele de mai sus sunt pe ceasul evenimentului. Așteptarea unei citiri `wall` este
  în secunde reale și se trece și ea pe ceasul evenimentului, ca fereastra senzorului real.
- Numele, categoria, zona și partenerul vin din harta din `seed_data`. Punctele unui eveniment
  sunt cele ale căror zone sunt ale lui.
"""

import json
from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from festflow import schemas
from festflow.models import QueueReading
from festflow.services import sensors
from festflow.services.clock import Clock

# O citire este la zi cât are cel mult atât pe ceasul evenimentului...
FRESH = timedelta(minutes=5)
# ...sau cât a fost primită cu mai puțin de atâtea secunde reale în urmă, fără timpul de pauză.
HEARD_SECONDS = 15
# Cu cât în urmă se caută citirea de comparat și cât de veche poate fi cel mult.
TREND_BACK = timedelta(minutes=5)
TREND_REACH = timedelta(minutes=10)
# O diferență de cel mult atâția oameni nu este tendință.
TREND_NOISE = 1
# Așteptarea estimată, în secunde: sub prima limită `free`, sub a doua `moderate`.
WAIT_LEVELS = (180, 480)
# Oameni la coadă: până la prima limită inclusiv `free`, până la a doua inclusiv `moderate`.
WAITING_LEVELS = (3, 10)


@dataclass(frozen=True)
class Reading:
    """O citire, cu momentul și așteptarea pe ceasul evenimentului."""

    at: datetime
    waiting: int
    wait_seconds: int | None
    virtual: bool
    received_at: datetime


@cache
def points() -> dict[str, dict[str, Any]]:
    """Punctele de interes din harta demo, după id."""
    demo_map = json.loads((Path(__file__).parents[1] / "seed_data/demo-map.geojson").read_text())
    features = (feature["properties"] for feature in demo_map["features"])
    return {point["id"]: point for point in features if point["kind"] == "poi"}


def level(waiting: int, wait_seconds: int | None) -> str:
    if wait_seconds is not None:
        free, moderate = WAIT_LEVELS
        return "free" if wait_seconds < free else "moderate" if wait_seconds < moderate else "busy"
    free, moderate = WAITING_LEVELS
    return "free" if waiting <= free else "moderate" if waiting <= moderate else "busy"


def trend(latest: Reading, readings: list[Reading]) -> str:
    earlier = [
        reading for reading in readings if latest.at - TREND_REACH <= reading.at < latest.at
    ]
    if not earlier:
        return "steady"
    target = latest.at - TREND_BACK
    compared = min(earlier, key=lambda reading: (abs(reading.at - target), latest.at - reading.at))
    change = latest.waiting - compared.waiting
    return "rising" if change > TREND_NOISE else "falling" if change < -TREND_NOISE else "steady"


def fresh(clock: Clock, latest: Reading) -> bool:
    """Coada se cunoaște: ultima citire este destul de nouă pe unul dintre cele două ceasuri."""
    return (
        clock.now - latest.at <= FRESH
        or sensors.silence(clock, latest.received_at) < HEARD_SECONDS
    )


def _columns(table: Any) -> tuple[Any, ...]:
    return (
        table.poi_id, table.measured_at, table.time_basis, table.waiting, table.wait_seconds,
        table.virtual, table.received_at,
    )  # fmt: skip


async def load(
    connection: AsyncConnection, clock: Clock, opens_at: datetime
) -> dict[str, list[Reading]]:
    """Citirile serii implicite de până acum, pe punct de interes: cele cu momentul în
    `[opens_at, now]`.

    Dintre citirile `event` se aduc doar cele de care e nevoie: ultima a fiecărui punct și cele
    cu cel mult `TREND_REACH` înaintea ei. Cele `wall` sunt puține și se aduc toate, fiindcă
    locul lor pe ceasul evenimentului se află abia aici.
    """
    on_event_clock = (
        select(
            *_columns(QueueReading),
            func.max(QueueReading.measured_at).over(partition_by=QueueReading.poi_id).label("last"),
        )
        .where(
            QueueReading.time_basis == "event",
            QueueReading.measured_at >= opens_at,
            QueueReading.measured_at <= clock.now,
        )
        .subquery()
    )
    needed = select(*_columns(on_event_clock.c)).where(
        on_event_clock.c.measured_at >= on_event_clock.c.last - TREND_REACH
    )
    on_wall_clock = select(*_columns(QueueReading)).where(QueueReading.time_basis == "wall")
    readings: dict[str, list[Reading]] = {}
    for statement in (needed, on_wall_clock):
        for row in await connection.execute(statement):
            at = clock.to_event(row.measured_at, row.time_basis)
            if not opens_at <= at <= clock.now:
                continue
            wait = row.wait_seconds
            if wait is not None and row.time_basis == "wall":
                ends = clock.to_event(row.measured_at + timedelta(seconds=wait), row.time_basis)
                wait = round((ends - at).total_seconds())
            readings.setdefault(row.poi_id, []).append(
                Reading(at, row.waiting, wait, row.virtual, row.received_at)
            )
    return readings


def current(
    event_id: str, clock: Clock, zones: Collection[str], readings: dict[str, list[Reading]]
) -> schemas.Queues:
    """Coada de acum pe fiecare punct al evenimentului care a trimis ceva, în ordinea id-ului."""
    queues = []
    virtual = False
    for poi_id in sorted(readings):
        point = points().get(poi_id)
        if point is None or point["zone_id"] not in zones:
            continue
        latest = max(readings[poi_id], key=lambda reading: (reading.at, reading.received_at))
        virtual = virtual or latest.virtual
        queues.append(
            schemas.PoiQueue.of(
                poi_id=poi_id,
                name=point["name"],
                category=point["category"],
                zone_id=point["zone_id"],
                brand=point.get("brand"),
                waiting=latest.waiting,
                wait_seconds=latest.wait_seconds,
                level=level(latest.waiting, latest.wait_seconds),
                trend=trend(latest, readings[poi_id]),
                measured_at=latest.at.replace(microsecond=0),
                status="ok" if fresh(clock, latest) else "no_data",
            )
        )
    return schemas.Queues(
        event_id=event_id, as_of=clock.now, simulated=clock.simulated or virtual, queues=queues
    )
