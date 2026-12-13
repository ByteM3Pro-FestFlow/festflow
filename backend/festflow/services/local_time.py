"""Ora locală a evenimentului, pentru ce scrie modelul (chatul și bucla agentului).

- Fusul orar este cel al evenimentului (`Event.timezone`), ca în `figures.py`; nimic nu îl scrie
  de mână.
- Promptul de sistem rămâne fără ceas și fără fus orar (aceiași octeți la fiecare apel, păstrați
  în cache). Ce se schimbă, ora de acum, intră în mesaje, după punctul de cache, prin
  `clock_line`: ora locală de acum lângă același moment în UTC, ca modelul să poată transforma
  orice moment UTC din unelte sau din document fără să socotească singur fusul.
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncConnection

from festflow.models import Event


async def event_timezone(connection: AsyncConnection, event_id: str) -> str | None:
    """Fusul orar al evenimentului sau `None` dacă evenimentul nu există."""
    return await connection.scalar(select(Event.timezone).where(Event.id == event_id))


def clock_line(now: datetime, timezone: str) -> str:
    """Rândul cu ora de acum, în ora locală și în UTC (de exemplu 20:04 lângă 17:04Z)."""
    local = now.astimezone(ZoneInfo(timezone))
    offset = local.strftime("%z")
    utc = now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"Ceasul evenimentului: acum este {local:%H:%M}, ora locală ({timezone}, "
        f"UTC{offset[:3]}:{offset[3:]}); același moment în UTC este {utc}."
    )
