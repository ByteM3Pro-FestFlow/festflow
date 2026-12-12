"""Vizitele, derivate din `zone_enter` și `zone_exit`, pe ceasul evenimentului.

Se calculează la fiecare citire din toate evenimentele primite până atunci, în ordinea în care
s-au întâmplat, nu în cea în care au sosit. Un eveniment întârziat corectează deci singur
cifrele și nu există o copie care să rămână în urmă.

Regulile:
- O ieșire încheie vizita la ora ei, oricât ar fi tăcut telefonul înainte. O ieșire fără
  intrare nu spune cât a stat omul, deci nu produce nimic.
- Zonele nu se suprapun: intrarea într-o zonă încheie vizita rămasă deschisă în alta. La fel,
  ieșirea din perimetru încheie vizita din zonă.
- Zonele sunt în perimetru: o intrare într-o zonă deschide și vizita în perimetru, dacă
  telefonul nu a anunțat-o.
- O a doua intrare în aceeași zonă continuă vizita deschisă.
- O vizită fără ieșire se încheie la ultimul semnal al telefonului, dacă acesta a tăcut apoi
  mai mult de `SILENCE`. O tăcere urmată de semnale noi, fără altă trecere, nu o întrerupe.
"""

from bisect import bisect_left
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from itertools import groupby
from operator import attrgetter
from uuid import UUID

from sqlalchemy import ColumnElement, Row, Select, Text, case, column, exists, select, true, values
from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy.orm import aliased

from festflow import config, schemas
from festflow.models import Device, LocationEvent, Ticket, Zone
from festflow.services.clock import Clock

SILENCE = timedelta(minutes=config.VISIT_SILENCE_MINUTES)
# Telefonul anunță o intrare după 2 minute continue înăuntru, cu ora primului punct.
CONFIRMATION = timedelta(minutes=2)


@dataclass(frozen=True)
class Crossing:
    """O intrare sau o ieșire. `previous_signal` este ultimul semn al telefonului de dinainte."""

    at: datetime
    zone_id: str
    enters: bool
    previous_signal: datetime | None = None


@dataclass(frozen=True)
class Visit:
    """Intervalul `[start, end)`. `end` lipsește cât telefonul este încă înăuntru."""

    zone_id: str
    start: datetime
    end: datetime | None = None

    def includes(self, moment: datetime) -> bool:
        return self.start <= moment and (self.end is None or moment < self.end)

    def within(
        self, start: datetime, end: datetime, now: datetime
    ) -> tuple[datetime, datetime] | None:
        """Partea din vizită din `[start, end)`, până acum; `None` dacă nu îl atinge."""
        first = max(self.start, start)
        last = min(self.end or now, end, now)
        # Cine tocmai a intrat are deja o vizită, de zero secunde.
        just_entered = self.includes(now) and first == now < end
        if last > first or just_entered:
            return first, last
        return None

    def seconds_within(self, start: datetime, end: datetime, now: datetime) -> float | None:
        """Cât din vizită cade, până acum, în `[start, end)`; `None` dacă nu îl atinge."""
        part = self.within(start, end, now)
        return None if part is None else (part[1] - part[0]).total_seconds()


class _Timeline:
    """Vizitele unui singur telefon, construite trecere cu trecere."""

    def __init__(self, perimeter_id: str) -> None:
        self.perimeter_id = perimeter_id
        self.visits: list[Visit] = []
        self.departures: list[datetime] = []
        self.inside_since: datetime | None = None
        self.zone: tuple[str, datetime] | None = None
        self.last_enter: datetime | None = None

    def apply(self, crossing: Crossing) -> None:
        if not crossing.enters:
            self._exit(crossing)
        elif crossing.zone_id == self.perimeter_id:
            self._enter_perimeter(crossing)
        else:
            self._enter_zone(crossing)
        if crossing.enters:
            self.last_enter = crossing.at

    def finish(self, now: datetime, last_signal: datetime | None) -> None:
        end = self._end_without_exit(now, last_signal)
        still_there = end == now
        self._close_zone(None if still_there else end)
        self._close_perimeter(None if still_there else end)

    def order(self, crossing: Crossing) -> int:
        """Ordinea trecerilor din aceeași secundă, când telefonul era în starea de acum.

        Întâi ieșirea din ce era deschis, apoi intrările, apoi restul ieșirilor: o intrare și
        o ieșire din aceeași secundă nu lasă în urmă o vizită deschisă.
        """
        if crossing.enters:
            return 1 if crossing.zone_id == self.perimeter_id else 2
        return 0 if self.zone is not None and self.zone[0] == crossing.zone_id else 3

    def _exit(self, crossing: Crossing) -> None:
        if crossing.zone_id == self.perimeter_id:
            # Omul a fost în perimetru până acum, dar asta nu spune că a fost și în zonă.
            self._close_zone(self._end_without_exit(crossing.at, crossing.previous_signal))
            if self._close_perimeter(crossing.at):
                self.departures.append(crossing.at)
        elif self.zone is not None and self.zone[0] == crossing.zone_id:
            self._close_zone(crossing.at)

    def _enter_perimeter(self, crossing: Crossing) -> None:
        end = self._end_without_exit(crossing.at, crossing.previous_signal)
        if end < crossing.at:
            self._close_zone(end)
            self._close_perimeter(end)
        if self.inside_since is None:
            self.inside_since = crossing.at

    def _enter_zone(self, crossing: Crossing) -> None:
        end = self._end_without_exit(crossing.at, crossing.previous_signal)
        if self.zone is not None and (self.zone[0] != crossing.zone_id or end < crossing.at):
            self._close_zone(end)
        if self.zone is None:
            self.zone = (crossing.zone_id, crossing.at)
        if self.inside_since is None:
            self.inside_since = crossing.at

    def _close_zone(self, end: datetime | None) -> None:
        if self.zone is not None:
            self._add(*self.zone, end)
            self.zone = None

    def _close_perimeter(self, end: datetime | None) -> bool:
        """Spune dacă a existat o vizită de încheiat."""
        start, self.inside_since = self.inside_since, None
        return start is not None and self._add(self.perimeter_id, start, end)

    def _add(self, zone_id: str, start: datetime, end: datetime | None) -> bool:
        if end is not None and end <= start:
            return False
        self.visits.append(Visit(zone_id, start, end))
        return True

    def _end_without_exit(self, at: datetime, last_signal: datetime | None) -> datetime:
        """Până când se știe că a ținut o vizită fără ieșire, judecând la ora `at`."""
        if last_signal is None or at - last_signal <= SILENCE:
            return at
        if self.last_enter is not None:
            last_signal = max(last_signal, self.last_enter + CONFIRMATION)
        # O intrare din aceeași secundă nu poate prelungi vizita dincolo de `at`.
        return min(last_signal, at)


def derive(
    crossings: Iterable[Crossing], perimeter_id: str, now: datetime, last_signal: datetime | None
) -> tuple[list[Visit], list[datetime]]:
    """Vizitele unui telefon și orele la care a ieșit din perimetru, după ce se știe la `now`."""
    timeline = _Timeline(perimeter_id)
    # Două intrări din aceeași secundă în zone diferite se contrazic; ordinea după zonă face ca
    # rezultatul să nu depindă de ordinea sosirii.
    ordered = sorted(crossings, key=attrgetter("at", "zone_id"))
    for _, simultaneous in groupby(ordered, key=attrgetter("at")):
        for crossing in sorted(simultaneous, key=timeline.order):
            timeline.apply(crossing)
    timeline.finish(now, last_signal)
    return timeline.visits, timeline.departures


@dataclass(frozen=True)
class Phone:
    device_id: UUID
    audience: schemas.Audience
    virtual: bool
    puppet: bool
    label: str | None
    visits: list[Visit]
    departures: list[datetime]


def until(clock: Clock, event: type[LocationEvent]) -> ColumnElement[bool]:
    """Evenimentele de până acum, fiecare pe ceasul lui.

    Un telefon cu ceasul înainte trimite momente din viitor; nu spun nimic despre acum.
    """
    return event.occurred_at <= case(
        (event.time_basis == "wall", clock.wall_now), else_=clock.now
    )


def latest_event(clock: Clock, *columns: str, where: Callable[..., ColumnElement[bool]]) -> Select:
    """Ultimul eveniment al fiecărui telefon care îndeplinește condiția, separat pe fiecare ceas."""
    bases = values(column("time_basis", Text), name="bases").data([("wall",), ("event",)])
    event = aliased(LocationEvent)
    latest = (
        select(event.occurred_at, *(getattr(event, name) for name in columns))
        .where(
            event.device_id == Device.id,
            event.time_basis == bases.c.time_basis,
            until(clock, event),
            where(event),
        )
        .order_by(event.occurred_at.desc())
        .limit(1)
        .lateral("latest")
    )
    return (
        select(Device.id.label("device_id"), bases.c.time_basis, latest)
        .select_from(Device)
        .join(bases, true())
        .join(latest, true())
    )


async def _merge_clocks(
    connection: AsyncConnection, clock: Clock, by_device: dict[UUID, list[Crossing]]
) -> None:
    """Reface `previous_signal` la telefoanele cu momente pe ambele ceasuri.

    Baza nu poate ordona `wall` cu `event`, deci semnalul dinainte se caută aici.
    """
    signals: dict[UUID, list[datetime]] = {}
    for row in await connection.execute(
        select(LocationEvent.device_id, LocationEvent.occurred_at, LocationEvent.time_basis).where(
            LocationEvent.device_id.in_(by_device), LocationEvent.type != "approach"
        )
    ):
        signals.setdefault(row.device_id, []).append(
            clock.to_event(row.occurred_at, row.time_basis)
        )
    for device, crossings in by_device.items():
        moments = sorted(signals[device])
        for index, crossing in enumerate(crossings):
            before = bisect_left(moments, crossing.at)
            crossings[index] = replace(
                crossing, previous_signal=moments[before - 1] if before else None
            )


async def load_phones(
    connection: AsyncConnection, event_id: str, clock: Clock, device_id: UUID | None = None
) -> list[Phone]:
    """Telefoanele care au trecut printr-o zonă a evenimentului, cu vizitele lor până acum."""
    perimeter_id = await connection.scalar(
        select(Zone.id).where(Zone.event_id == event_id, Zone.kind == "perimeter")
    )
    if perimeter_id is None:
        return []

    signal = aliased(LocationEvent)
    # `approach` vine de pe drum, deci nu arată că omul mai este înăuntru.
    previous_signal = (
        select(signal.occurred_at)
        .where(
            signal.device_id == LocationEvent.device_id,
            signal.time_basis == LocationEvent.time_basis,
            signal.occurred_at < LocationEvent.occurred_at,
            signal.type != "approach",
        )
        .order_by(signal.occurred_at.desc())
        .limit(1)
        .scalar_subquery()
    )
    has_ticket = exists().where(Ticket.device_id == Device.id, Ticket.event_id == event_id)
    crossings = (
        select(
            LocationEvent.device_id,
            LocationEvent.type,
            LocationEvent.occurred_at,
            LocationEvent.time_basis,
            LocationEvent.zone_id,
            previous_signal.label("previous_signal"),
            Device.virtual,
            Device.puppet,
            Device.label,
            has_ticket.label("has_ticket"),
        )
        .join(Zone, Zone.id == LocationEvent.zone_id)
        .join(Device, Device.id == LocationEvent.device_id)
        .where(Zone.event_id == event_id, until(clock, LocationEvent))
    )
    # `approach` vine de pe drum, deci nu arată că omul mai este înăuntru.
    last_signals = latest_event(clock, where=lambda event: event.type != "approach")
    if device_id is not None:
        crossings = crossings.where(LocationEvent.device_id == device_id)
        last_signals = last_signals.where(Device.id == device_id)

    by_device: dict[UUID, list[Crossing]] = {}
    owners: dict[UUID, Row] = {}
    for row in await connection.execute(crossings):
        at = clock.to_event(row.occurred_at, row.time_basis)
        if at > clock.now:
            continue
        previous = row.previous_signal and clock.to_event(row.previous_signal, row.time_basis)
        owners[row.device_id] = row
        by_device.setdefault(row.device_id, []).append(
            Crossing(at, row.zone_id, row.type == "zone_enter", previous)
        )
    last_signal: dict[UUID, datetime] = {}
    mixed: set[UUID] = set()
    for row in await connection.execute(last_signals):
        seen = clock.to_event(row.occurred_at, row.time_basis)
        if row.device_id in last_signal:
            mixed.add(row.device_id)
        last_signal[row.device_id] = max(seen, last_signal.get(row.device_id, seen))
    if mixed := mixed & by_device.keys():
        await _merge_clocks(connection, clock, {device: by_device[device] for device in mixed})
    phones = []
    for device, items in by_device.items():
        owner = owners[device]
        derived, departures = derive(items, perimeter_id, clock.now, last_signal.get(device))
        phones.append(
            Phone(
                device_id=device,
                audience="ticket" if owner.has_ticket else "promenade",
                virtual=owner.virtual,
                puppet=owner.puppet,
                label=owner.label,
                visits=derived,
                departures=departures,
            )
        )
    return phones
