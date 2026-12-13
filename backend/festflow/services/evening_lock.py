"""Golirea serii se exclude cu orice scriere despre telefoane.

Altfel, un eveniment sau un bilet scris în timpul golirii ar arăta spre un telefon tocmai șters.
Scrierile obișnuite nu se așteaptă între ele. Regula ține și pentru tabelele serii ale agentului
de operațiuni: tablourile, comenzile, deciziile cu acțiunile lor și problemele.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncConnection

KEY = 2025_07_12


async def writing(connection: AsyncConnection) -> None:
    await connection.execute(select(func.pg_advisory_xact_lock_shared(KEY)))


async def emptying(connection: AsyncConnection) -> None:
    await connection.execute(select(func.pg_advisory_xact_lock(KEY)))
