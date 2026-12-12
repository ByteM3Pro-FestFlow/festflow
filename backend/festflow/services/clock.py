"""Ceasul evenimentului (contracts/README.md, „Timp simulat”).

Deocamdată există doar modul `real`: ceasul evenimentului este ora serverului, iar un moment
`wall` este deja pe el. `PUT /v1/simulation/clock` va schimba doar funcția `current`. Atunci
`to_event` trebuie să folosească ancora în vigoare la momentul evenimentului, nu pe cea de
acum: altfel evenimentele vechi s-ar deplasa la fiecare pauză sau schimbare de viteză.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class Clock:
    """`now` este pe ceasul evenimentului; `wall_now`, pe cel real."""

    now: datetime
    wall_now: datetime
    simulated: bool = False

    def to_event(self, moment: datetime, time_basis: str) -> datetime:
        """Un moment trimis de telefon, trecut pe ceasul evenimentului."""
        return moment


async def current(connection: AsyncConnection) -> Clock:
    now = datetime.now(UTC).replace(microsecond=0)
    return Clock(now=now, wall_now=now)
