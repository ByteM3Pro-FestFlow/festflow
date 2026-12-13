"""Coada de comenzi pentru simulator (contracts/README.md, „Operațiuni și agent”).

Simulatorul nu primește conexiuni: citește des coada și raportează rezultatul fiecărei comenzi.

- O comandă intră în coadă `pending`, cu `sequence` dat de bază. Numărul crește mereu și nu o ia
  de la capăt, nici după golirea serii.
- Citirea nu consumă: o comandă rămâne în listă până primește un rezultat sau expiră.
- O comandă fără rezultat la mai mult de `COMMAND_EXPIRY_SECONDS` secunde reale după `created_at`
  devine `expired` la următoarea citire a cozii. Exact la limită este încă `pending`. Pauza
  simulării nu oprește acest termen: simulatorul citește și aplică și cât ceasul stă.
- Un rezultat se păstrează o singură dată, sub blocarea rândului (`SELECT ... FOR UPDATE`).
  Același `status` trimis a doua oară primește tot comanda păstrată și nu schimbă nimic (restul
  câmpurilor se ignoră, ca în contract); alt `status` primește 409.
- Un rezultat sosit după expirare se păstrează: spune ce s-a întâmplat de fapt în simulare.
- `purpose` (`apply` sau `undo`) este doar al backend-ului și nu apare în niciun răspuns.

`created_at` și `resolved_at` sunt ore reale, date de bază; `issued_at` este pe ceasul
evenimentului, din `clock.py`.

Blocările, de care trebuie să țină oricine scrie în `simulation_commands`:

- Orice funcție de aici care scrie (`enqueue`, `expire_stale`, `expire_other_runs`, `record`) ia
  întâi `evening_lock.writing`, înaintea oricărui rând. Golirea serii ia aceeași blocare exclusiv
  înainte să șteargă comenzile, deci nu ajunge niciodată să blocheze rânduri în altă ordine decât
  o citire a cozii: una o așteaptă pe cealaltă. Blocarea este comună între cei care scriu, deci
  două citiri ale cozii sau o citire și un `enqueue` nu se așteaptă. Luată a doua oară în aceeași
  tranzacție (de exemplu în `operations.store`), nu schimbă nimic.
- Ordinea este mereu: `evening_lock.writing`, apoi `order_lock` (doar cine ia un număr), apoi
  rândul evenimentului din `operations_snapshots`, apoi celelalte rânduri. Cine ține deja rânduri
  și abia apoi ia blocarea serii poate intra în impas cu o golire care așteaptă: de aceea
  apelantul ia blocarea serii la începutul tranzacției.
- `enqueue` citește rularea cu `SELECT ... FOR SHARE` pe rândul tabloului (fără rând, nimic de
  blocat): un tablou păstrat în același timp așteaptă sfârșitul tranzacției care pune comanda în
  coadă și apoi o vede, iar o comandă pusă în coadă cât se păstrează un tablou așteaptă tabloul și
  ia rularea lui. Așa nicio comandă a unei rulări înlocuite nu rămâne `pending`. Fără rând (primul
  tablou al serii), `operations.store` ia `order_lock` înainte să-l scrie, cu același efect.
- Cine expiră mai multe comenzi deodată (`expire_stale`, `expire_other_runs`) le blochează în
  ordinea `sequence`, cu `SELECT ... ORDER BY sequence FOR UPDATE`, și abia apoi le schimbă.
  Altfel citirea cozii și un tablou nou ar putea bloca aceleași comenzi în ordini diferite (după
  planul fiecărei instrucțiuni) și s-ar aștepta una pe alta.
- `created_at` este `now()` din bază, adică începutul tranzacției care pune comanda în coadă. O
  tranzacție lungă îi lasă simulatorului mai puțin de COMMAND_EXPIRY_SECONDS după ce comanda
  devine vizibilă, deci tranzacția apelantului trebuie să fie scurtă.
- `enqueue` ia și `order_lock` (după blocarea serii), ca numerele `sequence` să devină vizibile
  în ordinea în care au fost luate: altfel o citire cu `after` ar sări peste o comandă încă
  nescrisă. Blocarea ține până la sfârșitul tranzacției și oprește orice altă scriere de
  comenzi sau de decizii, încă un motiv ca tranzacția să fie scurtă.
- Comenzile expiră doar la citirea cozii. Cine are nevoie de expirare fără o citire (trecerea
  periodică a serviciului de decizii) cheamă singur `expire_stale(connection)`; funcția își ia
  singură blocarea serii.
"""

from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import Select, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.errors import ApiError, not_found
from festflow.models import OperationsSnapshot, SimulationCommand
from festflow.services import clock, estimates, evening_lock

# Secunde reale fără rezultat după care o comandă expiră.
COMMAND_EXPIRY_SECONDS = config.COMMAND_EXPIRY_SECONDS
# Cheia blocării de ordine (`order_lock`); alta decât `evening_lock.KEY`.
ORDER_KEY = 2025_07_13
# Cele mai multe comenzi dintr-o citire a cozii, ca în contract.
PAGE_SIZE = 100
# `sequence` este `bigint`: peste acest număr nu poate exista nicio comandă.
MAX_SEQUENCE = 2**63 - 1

Purpose = Literal["apply", "undo"]
Verdict = Literal["store", "repeat", "conflict"]

_COLUMNS = (
    SimulationCommand.id,
    SimulationCommand.sequence,
    SimulationCommand.event_id,
    SimulationCommand.run_id,
    SimulationCommand.issuer,
    SimulationCommand.decision_id,
    SimulationCommand.action,
    SimulationCommand.status,
    SimulationCommand.created_at,
    SimulationCommand.result,
)


def normalise_notified(notified: dict[str, Any]) -> dict[str, Any]:
    """`effect.notified` vine de la simulator, deci regula din `Count` se aplică din nou aici.

    Între 1 și 9 telefoane, o valoare lângă `hidden: true` sau `hidden: false` fără valoare
    (contractul îl permite, dar nu spune câți) devine `{"hidden": true}`, fără valoare. Zero
    rămâne zero; de la 10 în sus cifra se arată.
    """
    value = notified.get("value")
    if notified.get("hidden") or value is None or estimates.is_hidden(value):
        return {"hidden": True}
    return notified


def _stored_result(result: schemas.CommandResult) -> dict[str, Any]:
    """Corpul păstrat în bază: cel trimis, cu `notified` adus la regula pragului."""
    body = result.model_dump(mode="json", exclude_none=True)
    effect = body.get("effect", {})
    if "notified" in effect:
        effect["notified"] = normalise_notified(effect["notified"])
    return body


def verdict(stored: dict[str, Any] | None, result: schemas.CommandResult) -> Verdict:
    """Ce se face cu un rezultat nou, după cel păstrat: se păstrează, se repetă sau e conflict."""
    if stored is None:
        return "store"
    return "repeat" if stored["status"] == result.status else "conflict"


def _command(row: Any) -> schemas.SimulationCommand:
    return schemas.SimulationCommand.of(
        id=row.id, sequence=row.sequence, event_id=row.event_id, run_id=row.run_id,
        issuer=row.issuer, decision_id=row.decision_id, action=row.action, status=row.status,
        created_at=row.created_at, result=row.result,
    )  # fmt: skip


def _select() -> Select:
    return select(*_COLUMNS)


async def _run_id(connection: AsyncConnection, event_id: str) -> str | None:
    """Rularea tabloului operațional păstrat acum pentru eveniment, dacă există unul.

    Rândul tabloului rămâne blocat `FOR SHARE` până la sfârșitul tranzacției: un tablou nou
    așteaptă comanda și o expiră, iar unul care se păstrează chiar acum este așteptat.
    """
    return await connection.scalar(
        select(OperationsSnapshot.run_id)
        .where(OperationsSnapshot.event_id == event_id)
        .with_for_update(read=True)
    )


async def order_lock(connection: AsyncConnection) -> None:
    """Numerele se scriu în ordinea în care au fost luate.

    Cine ia un `sequence` de comandă sau un `revision` de decizie ia întâi această blocare, DUPĂ
    `evening_lock.writing` și niciodată înaintea ei; o ține până la sfârșitul tranzacției. Altfel
    o tranzacție care a luat 10 și încă e deschisă ar fi întrecută de una care a luat 11 și s-a
    încheiat: simulatorul ar citi 11, ar cere apoi `after=11` și n-ar mai vedea niciodată 10.
    Cine doar citește nu ia nimic. Un al doilea apel în aceeași tranzacție nu schimbă nimic.
    """
    await connection.execute(select(func.pg_advisory_xact_lock(ORDER_KEY)))


async def enqueue(
    connection: AsyncConnection,
    *,
    event_id: str,
    issuer: schemas.CommandIssuer,
    action: schemas.Action,
    decision_id: UUID | None = None,
    action_id: UUID | None = None,
    purpose: Purpose = "apply",
) -> schemas.SimulationCommand:
    """Pune o comandă în coadă, în tranzacția apelantului. `run_id` este al tabloului operațional
    păstrat în acea clipă (None dacă nu există). `issued_at` este ora de acum de pe ceasul evenimentului."""
    # Golirea serii nu trebuie să lase în urmă o comandă scrisă în timpul ei.
    await evening_lock.writing(connection)
    await order_lock(connection)
    now = await clock.current(connection)
    statement = (
        insert(SimulationCommand)
        .values(
            id=uuid4(),
            event_id=event_id,
            run_id=await _run_id(connection, event_id),
            issuer=issuer,
            decision_id=decision_id,
            action_id=action_id,
            purpose=purpose,
            action=action.model_dump(mode="json", by_alias=True, exclude_none=True),
            issued_at=now.now,
        )
        .returning(*_COLUMNS)
    )
    return _command((await connection.execute(statement)).one())


async def get(connection: AsyncConnection, command_id: UUID) -> schemas.SimulationCommand | None:
    row = (await connection.execute(_select().where(SimulationCommand.id == command_id))).first()
    return None if row is None else _command(row)


async def expire_stale(connection: AsyncConnection, now: datetime | None = None) -> list[UUID]:
    """Trece în `expired` comenzile `pending` mai vechi de COMMAND_EXPIRY_SECONDS; întoarce id-urile lor.

    `now` este ora reală; implicit, ora tranzacției din bază, aceeași care a dat `created_at`.
    Se poate chema singură, în orice tranzacție: își ia blocarea serii.
    """
    await evening_lock.writing(connection)
    moment = func.now() if now is None else now
    # Strict mai vechi decât termenul: la exact COMMAND_EXPIRY_SECONDS comanda încă așteaptă.
    deadline = moment - timedelta(seconds=COMMAND_EXPIRY_SECONDS)
    return await _expire(
        connection,
        moment,
        SimulationCommand.status == "pending",
        SimulationCommand.created_at < deadline,
    )


async def expire_other_runs(connection: AsyncConnection, event_id: str, run_id: str) -> list[UUID]:
    """Trece în `expired` comenzile `pending` ale evenimentului emise pentru altă rulare (sau fără rulare)."""
    await evening_lock.writing(connection)
    return await _expire(
        connection,
        func.now(),
        SimulationCommand.event_id == event_id,
        SimulationCommand.status == "pending",
        SimulationCommand.result.is_(None),
        or_(SimulationCommand.run_id.is_(None), SimulationCommand.run_id != run_id),
    )


async def _expire(connection: AsyncConnection, moment: Any, *conditions: Any) -> list[UUID]:
    """Blochează comenzile găsite în ordinea `sequence`, apoi le trece în `expired`.

    Oricine expiră comenzi le blochează în aceeași ordine, oricare ar fi planul instrucțiunii,
    deci două expirări deodată (o citire a cozii și un tablou nou) nu se pot aștepta reciproc.
    """
    locked = (
        select(SimulationCommand.sequence)
        .where(*conditions)
        .order_by(SimulationCommand.sequence)
        .with_for_update()
    )
    sequences = list(await connection.scalars(locked))
    if not sequences:
        return []
    statement = (
        update(SimulationCommand)
        .where(SimulationCommand.sequence.in_(sequences))
        .values(status="expired", resolved_at=moment)
        .returning(SimulationCommand.id)
    )
    return list((await connection.scalars(statement)).all())


async def pending(engine: AsyncEngine, after: int = 0) -> schemas.SimulationCommandList:
    """Comenzile care așteaptă, după `after`, în ordinea `sequence`; cele expirate ies întâi.

    `expire_stale` ia blocarea serii înaintea oricărui rând, deci o golire a serii pornită în
    același timp așteaptă citirea sau este așteptată de ea, fără impas.
    """
    async with engine.begin() as connection:
        await expire_stale(connection)
        if after >= MAX_SEQUENCE:
            return schemas.SimulationCommandList(commands=[])
        rows = await connection.execute(
            _select()
            .where(SimulationCommand.status == "pending", SimulationCommand.sequence > after)
            .order_by(SimulationCommand.sequence)
            .limit(PAGE_SIZE)
        )
        return schemas.SimulationCommandList(commands=[_command(row) for row in rows])


async def record(
    connection: AsyncConnection, command_id: UUID, result: schemas.CommandResult
) -> tuple[schemas.SimulationCommand, bool]:
    """Păstrează rezultatul, în tranzacția apelantului. Întoarce comanda și dacă s-a schimbat ceva.

    Rândul rămâne blocat până la sfârșitul tranzacției, deci două rezultate trimise deodată
    trec unul după altul: al doilea îl vede pe primul.
    """
    await evening_lock.writing(connection)
    locked = _select().where(SimulationCommand.id == command_id).with_for_update()
    row = (await connection.execute(locked)).first()
    if row is None:
        raise not_found("Comanda")
    match verdict(row.result, result):
        case "repeat":
            return _command(row), False
        case "conflict":
            raise ApiError(409, "conflict", "Comanda are deja un rezultat cu altă stare.")
    statement = (
        update(SimulationCommand)
        .where(SimulationCommand.id == command_id)
        .values(
            status=result.status,
            result=_stored_result(result),
            resolved_at=func.now(),
        )
        .returning(*_COLUMNS)
    )
    return _command((await connection.execute(statement)).one()), True


async def report(
    engine: AsyncEngine, command_id: UUID, result: schemas.CommandResult
) -> schemas.SimulationCommand:
    """Rezultatul trimis de simulator, într-o tranzacție a lui. Vezi `record`."""
    async with engine.begin() as connection:
        command, _ = await record(connection, command_id, result)
    return command
