"""Modul agentului, starea lui și regulile organizatorului.

Regulile:

- Agentul este disponibil (`available`) doar cu `AGENT_ENABLED` pornit și cu cheia modelului
  sau cu modelul cu reguli fixe (`AGENT_SCRIPTED`). Fără ele, `status` este `off` în orice mod,
  iar `model` lipsește.
- `model` numește modelul care decide: `SCRIPTED_MODEL` („scripted”, aceeași valoare pe care o
  poartă deciziile lui) cu `AGENT_SCRIPTED`, altfel `MODEL`. Constanta stă aici, nu se importă
  din bucla agentului, ca starea să nu încarce bucla când agentul este oprit.
- Fără rând pentru eveniment, modul este `off`, iar `updated_at` este momentul cererii.
- `set_mode` este o singură instrucțiune (`INSERT ... ON CONFLICT`), deci două cereri deodată nu
  fac două rânduri. Un mod nou golește pauza: omul care schimbă modul îi dă agentului un început
  curat. Același mod încă o dată nu schimbă nimic, nici `updated_at`.
- `pause` și `resume` sunt pentru bucla agentului și ating doar pauza și `updated_at`. Nu fac nimic
  când starea ar rămâne aceeași: aceeași pauză încă o dată nu mută `updated_at`. În modul `off` nu
  există pauză.
- Orice schimbare a ce ar întoarce `get` (modul, `status`, `paused_reason`) se anunță pe fluxul
  live cu mesajul `agent`, după `commit`. `note_decision` nu anunță nimic: mesajul `decision` o face.
- `updated_at` este ora reală a bazei (`now()`), nu ceasul evenimentului.
- Regulile organizatorului sunt text liber, păstrat și dat mai departe așa cum l-a scris omul, fără
  spațiile de la margini. Codul nu le interpretează. Cel mult 20 pe eveniment; verificarea și
  adăugarea stau în aceeași tranzacție, după rândul evenimentului, ca două adăugări deodată să nu
  treacă amândouă de 20. Ordinea este cea a adăugării (`created_at`, apoi `id`).
- Cheia modelului nu se citește aici decât ca să se știe dacă există; nu ajunge nicăieri.
"""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Row, delete, func, literal_column, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import config, schemas
from festflow.errors import ApiError
from festflow.models import AgentPolicy, AgentState, Event
from festflow.services import live
from festflow.services.figures import require_event

MODEL = "claude-opus-5-5"
# Valoarea `agent_scripted.MODEL`; un test verifică că sunt la fel.
SCRIPTED_MODEL = "scripted"
MAX_POLICIES = 20
MAX_POLICY_LENGTH = 280

_STATE = (
    AgentState.mode,
    AgentState.paused_code,
    AgentState.paused_message,
    AgentState.last_decision_at,
    AgentState.updated_at,
)
_POLICY = (AgentPolicy.id, AgentPolicy.text, AgentPolicy.source, AgentPolicy.created_at)


def available() -> bool:
    return config.AGENT_ENABLED and (config.ANTHROPIC_API_KEY_SET or config.AGENT_SCRIPTED)


def deciding_model() -> str:
    """Modelul care decide acum: cel cu reguli fixe cu `AGENT_SCRIPTED`, altfel cel adevărat."""
    return SCRIPTED_MODEL if config.AGENT_SCRIPTED else MODEL


def describe(
    event_id: str,
    mode: str,
    paused_code: str | None,
    paused_message: str | None,
    last_decision_at: datetime | None,
    updated_at: datetime,
) -> schemas.AgentState:
    ready = available()
    if mode == "off" or not ready:
        status = "off"
    elif paused_code is not None:
        status = "paused"
    else:
        status = "running"
    reason = None
    if status == "paused":
        reason = schemas.Refusal(code=paused_code, message=paused_message or "")
    return schemas.AgentState.of(
        event_id=event_id,
        mode=mode,
        status=status,
        available=ready,
        paused_reason=reason,
        model=deciding_model() if ready else None,
        last_decision_at=last_decision_at,
        updated_at=updated_at,
    )


def _of(event_id: str, row: Row) -> schemas.AgentState:
    return describe(
        event_id, row.mode, row.paused_code, row.paused_message, row.last_decision_at, row.updated_at
    )


def _seen(state: schemas.AgentState) -> tuple:
    """Ce vede omul; o schimbare a lui se anunță pe fluxul live."""
    return state.mode, state.status, state.paused_reason


async def _row(connection: AsyncConnection, event_id: str, *, lock: bool = False) -> Row | None:
    query = select(*_STATE).where(AgentState.event_id == event_id)
    if lock:
        query = query.with_for_update()
    return (await connection.execute(query)).one_or_none()


async def _without_row(connection: AsyncConnection, event_id: str) -> schemas.AgentState:
    return describe(event_id, "off", None, None, None, await connection.scalar(select(func.now())))


async def get(connection: AsyncConnection, event_id: str) -> schemas.AgentState:
    await require_event(connection, event_id)
    row = await _row(connection, event_id)
    return await _without_row(connection, event_id) if row is None else _of(event_id, row)


async def mode(connection: AsyncConnection, event_id: str) -> str:
    return await connection.scalar(select(AgentState.mode).where(AgentState.event_id == event_id)) or "off"


async def set_mode(engine: AsyncEngine, event_id: str, mode: str) -> schemas.AgentState:
    statement = (
        insert(AgentState)
        .values(event_id=event_id, mode=mode, updated_at=func.now())
        .on_conflict_do_update(
            index_elements=[AgentState.event_id],
            set_={"mode": mode, "paused_code": None, "paused_message": None, "updated_at": func.now()},
            where=AgentState.mode != mode,
        )
        # `xmax` este 0 doar pentru un rând abia adăugat, nu pentru unul schimbat.
        .returning(*_STATE, literal_column("xmax = 0").label("inserted"))
    )
    async with engine.begin() as connection:
        await require_event(connection, event_id)
        row = (await connection.execute(statement)).one_or_none()
        if row is None:
            # Avea deja modul acesta: nimic nu se schimbă.
            return _of(event_id, await _row(connection, event_id))
    state = _of(event_id, row)
    # Un rând nou în modul `off` arată ca lipsa rândului.
    if not (row.inserted and mode == "off"):
        live.publish(event_id, "agent", state)
    return state


async def _change_pause(
    engine: AsyncEngine, event_id: str, reason: schemas.Refusal | None
) -> schemas.AgentState:
    async with engine.begin() as connection:
        await require_event(connection, event_id)
        row = await _row(connection, event_id, lock=True)
        if row is None:
            return await _without_row(connection, event_id)
        before = _of(event_id, row)
        code = None if reason is None else reason.code
        if row.paused_code == code or (reason is not None and row.mode == "off"):
            return before
        row = (
            await connection.execute(
                update(AgentState)
                .where(AgentState.event_id == event_id)
                .values(
                    paused_code=code,
                    paused_message=None if reason is None else reason.message,
                    updated_at=func.now(),
                )
                .returning(*_STATE)
            )
        ).one()
    state = _of(event_id, row)
    if _seen(state) != _seen(before):
        live.publish(event_id, "agent", state)
    return state


async def pause(engine: AsyncEngine, event_id: str, code: str, message: str) -> schemas.AgentState:
    """Agentul se oprește singur: `code` ca în `Refusal`, `message` în română, cel mult 300 de
    caractere. Un cod sau un mesaj greșit, gol ori doar din spații, este o greșeală de program și
    ridică `ValueError`, înainte să se scrie sau să se anunțe ceva."""
    if not code.strip() or not message.strip():
        raise ValueError("O pauză cere un cod și un mesaj care nu sunt goale.")
    return await _change_pause(engine, event_id, schemas.Refusal(code=code, message=message))


async def resume(engine: AsyncEngine, event_id: str) -> schemas.AgentState:
    return await _change_pause(engine, event_id, None)


async def note_decision(connection: AsyncConnection, event_id: str, decided_at: datetime) -> None:
    """Momentul ultimei decizii, pe ceasul evenimentului, în tranzacția care o păstrează."""
    await connection.execute(
        insert(AgentState)
        .values(event_id=event_id, last_decision_at=decided_at)
        .on_conflict_do_update(
            index_elements=[AgentState.event_id], set_={"last_decision_at": decided_at}
        )
    )


# --- Regulile organizatorului ---


def _policy(row: Row) -> schemas.Policy:
    return schemas.Policy(id=row.id, text=row.text, source=row.source, created_at=row.created_at)


def _ordered(event_id: str):
    return (
        select(*_POLICY)
        .where(AgentPolicy.event_id == event_id)
        .order_by(AgentPolicy.created_at, AgentPolicy.id)
    )


async def list_policies(connection: AsyncConnection, event_id: str) -> schemas.PolicyList:
    await require_event(connection, event_id)
    rows: Sequence[Row] = (await connection.execute(_ordered(event_id))).all()
    return schemas.PolicyList(event_id=event_id, policies=[_policy(row) for row in rows])


async def add_policy(
    engine: AsyncEngine, event_id: str, body: schemas.PolicyCreate
) -> schemas.Policy:
    async with engine.begin() as connection:
        # Rândul evenimentului ține adăugările la rând. `FOR NO KEY UPDATE` nu oprește scrierile
        # care doar arată spre eveniment.
        found = await connection.scalar(
            select(Event.id).where(Event.id == event_id).with_for_update(key_share=True)
        )
        if found is None:
            await require_event(connection, event_id)
        # Textul se verifică după eveniment: un eveniment necunoscut dă 404 și cu un text gol.
        text = body.text.strip()
        if not 1 <= len(text) <= MAX_POLICY_LENGTH:
            raise ApiError(
                422,
                "invalid",
                f"Regula trebuie să aibă între 1 și {MAX_POLICY_LENGTH} de caractere.",
            )
        count = await connection.scalar(
            select(func.count()).select_from(AgentPolicy).where(AgentPolicy.event_id == event_id)
        )
        if count >= MAX_POLICIES:
            raise ApiError(
                409,
                "too_many_policies",
                f"Agentul are deja {MAX_POLICIES} de reguli. Șterge una înainte să adaugi alta.",
            )
        row = (
            await connection.execute(
                insert(AgentPolicy)
                .values(
                    id=uuid4(),
                    event_id=event_id,
                    text=text,
                    source=body.source or "human",
                    # Ora de după așteptarea rândului, ca ordinea să fie cea a adăugării.
                    created_at=func.clock_timestamp(),
                )
                .returning(*_POLICY)
            )
        ).one()
    return _policy(row)


async def delete_policy(engine: AsyncEngine, event_id: str, policy_id: UUID) -> bool:
    """`False` dacă evenimentul nu are regula, fie că nu există, fie că este a altui eveniment."""
    async with engine.begin() as connection:
        await require_event(connection, event_id)
        deleted = await connection.scalar(
            delete(AgentPolicy)
            .where(AgentPolicy.id == policy_id, AgentPolicy.event_id == event_id)
            .returning(AgentPolicy.id)
        )
    return deleted is not None


async def policy_texts(connection: AsyncConnection, event_id: str) -> list[str]:
    """Textele regulilor, cele mai vechi primele, pentru contextul agentului."""
    return [row.text for row in await connection.execute(_ordered(event_id))]
