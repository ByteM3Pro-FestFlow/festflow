"""Ceasul evenimentului (contracts/README.md, „Timp simulat”).

Fiecare pornire, pauză sau schimbare de viteză adaugă o ancoră și le păstrează pe cele dinainte.
Un moment `wall` se așază cu ancora în vigoare atunci când s-a întâmplat, nu cu cea de acum:
altfel evenimentele vechi s-ar deplasa la fiecare schimbare a ceasului.
"""

from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.errors import ApiError
from festflow.models import ClockAnchor

YEARS = range(2000, 2101)


@dataclass(frozen=True)
class Anchor:
    wall: datetime
    event: datetime
    speed: float
    running: bool

    def at(self, wall: datetime) -> datetime:
        if not self.running:
            return self.event
        return self.event + (wall - self.wall) * self.speed


@dataclass(frozen=True)
class Clock:
    """`now` este pe ceasul evenimentului; `wall_now`, pe cel real.

    `anchors` sunt în ordinea orei reale; fără niciuna, ceasul este în modul `real`.
    """

    now: datetime
    wall_now: datetime
    simulated: bool = False
    anchors: tuple[Anchor, ...] = ()

    def to_event(self, moment: datetime, time_basis: str) -> datetime:
        """Un moment trimis de telefon, trecut pe ceasul evenimentului."""
        if time_basis == "event":
            return moment
        index = bisect_right(self.anchors, moment, key=lambda anchor: anchor.wall)
        # Înainte de prima ancoră, ceasul era cel real.
        return self.anchors[index - 1].at(moment) if index else moment


def _floor(moment: datetime) -> datetime:
    return moment.replace(microsecond=0)


def _clock(anchors: tuple[Anchor, ...], wall_now: datetime) -> Clock:
    now = anchors[-1].at(wall_now) if anchors else wall_now
    return Clock(now=_floor(now), wall_now=wall_now, simulated=bool(anchors), anchors=anchors)


async def current(connection: AsyncConnection) -> Clock:
    rows = await connection.execute(
        select(ClockAnchor.wall, ClockAnchor.event, ClockAnchor.speed, ClockAnchor.running)
        .order_by(ClockAnchor.wall, ClockAnchor.id)
    )  # fmt: skip
    return _clock(tuple(Anchor(*row) for row in rows), datetime.now(UTC))


def describe(clock: Clock) -> schemas.Clock:
    wall_now = _floor(clock.wall_now)
    if not clock.anchors:
        return schemas.Clock(
            mode="real", running=True, speed=1, now=clock.now, wall_now=wall_now,
            anchor_event=clock.now, anchor_wall=clock.now,
        )  # fmt: skip
    anchor = clock.anchors[-1]
    return schemas.Clock(
        mode="simulated", running=anchor.running, speed=anchor.speed, now=clock.now,
        wall_now=wall_now, anchor_event=anchor.event, anchor_wall=anchor.wall,
    )  # fmt: skip


async def get_clock(engine: AsyncEngine) -> schemas.Clock:
    async with engine.connect() as connection:
        return describe(await current(connection))


async def set_clock(engine: AsyncEngine, update: schemas.ClockUpdate) -> schemas.Clock:
    if update.now.year not in YEARS:
        # Un ceas aproape de marginile calendarului ar strica, la primul calcul, toate citirile.
        raise ApiError(422, "invalid", "Ora serii trebuie să fie între 2000 și 2100.")
    called_at = datetime.now(UTC)
    # Contractul trimite ancora în secunde întregi. Dacă s-ar păstra fracțiunea, un client care
    # calculează ora din răspuns ar greși cu până la `speed` secunde de eveniment.
    wall = _floor(called_at)
    event = update.now
    if update.running:
        elapsed = (called_at - wall).total_seconds() * update.speed
        event -= timedelta(seconds=round(elapsed))
    values = {"wall": wall, "event": event, "speed": update.speed, "running": update.running}
    async with engine.begin() as connection:
        await connection.execute(insert(ClockAnchor).values(values))
        return describe(await current(connection))
