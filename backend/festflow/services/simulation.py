"""Apelurile simulatorului și ale marionetei: telefoane virtuale, ținte, golirea serii."""

from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from festflow import schemas
from festflow.errors import ApiError, not_found
from festflow.models import (
    AgentDecision,
    AgentDecisionAction,
    AgentState,
    ClockAnchor,
    Device,
    Event,
    LocationEvent,
    OperationsSnapshot,
    Performance,
    Preference,
    PuppetTarget,
    QueueReading,
    SensorReading,
    SimulationCommand,
    SituationProblem,
    Ticket,
)
from festflow.services import evening_lock, live

# Biletele emise pentru telefoanele virtuale; cele demo, `FF-DEMO-…`, au alt prefix.
TICKET_PREFIX = "FF-SIM-"


async def provision_devices(
    engine: AsyncEngine, batch: schemas.VirtualDeviceBatch
) -> schemas.ProvisionResult:
    event_id = batch.event_id
    # La un id repetat în același lot contează ultima variantă.
    devices = {device.device_id: device for device in batch.devices}
    # Aceeași ordine în orice lot: două apeluri simultane nu se blochează reciproc.
    ordered = [devices[device_id] for device_id in sorted(devices)]
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        if await connection.scalar(select(Event.id).where(Event.id == event_id)) is None:
            raise not_found("Evenimentul")
        wanted = {artist for device in ordered for artist in device.favorite_artist_ids}
        known = await connection.scalars(
            select(Performance.artist_id).where(Performance.event_id == event_id).distinct()
        )
        if unknown := wanted - set(known):
            raise ApiError(
                422, "unknown_artist", f"Nu sunt în program: {', '.join(sorted(unknown))}."
            )
        statement = insert(Device)
        await connection.execute(
            statement.on_conflict_do_update(
                index_elements=[Device.id],
                set_={
                    name: statement.excluded[name] for name in ("virtual", "puppet", "label")
                },
            ),
            [
                {
                    "id": device.device_id,
                    "virtual": True,
                    "puppet": bool(device.puppet),
                    "label": device.label,
                }
                for device in ordered
            ],
        )
        statement = insert(Preference)
        await connection.execute(
            statement.on_conflict_do_update(
                index_elements=[Preference.device_id, Preference.event_id],
                set_={
                    "favorite_artist_ids": statement.excluded.favorite_artist_ids,
                    "updated_at": func.now(),
                },
            ).values(updated_at=func.now()),
            [
                {
                    "device_id": device.device_id,
                    "event_id": event_id,
                    "favorite_artist_ids": device.favorite_artist_ids,
                }
                for device in ordered
            ],
        )
        with_ticket = [device.device_id for device in ordered if device.has_ticket]
        # Un telefon care are deja un bilet, de exemplu un iPhone al echipei, îl păstrează.
        already = set(
            await connection.scalars(
                select(Ticket.device_id).where(
                    Ticket.event_id == event_id, Ticket.device_id.in_(with_ticket)
                )
            )
        )
        tickets = [
            {"code": f"{TICKET_PREFIX}{device_id}", "event_id": event_id, "device_id": device_id}
            for device_id in with_ticket
            if device_id not in already
        ]
        if tickets:
            await connection.execute(
                insert(Ticket)
                .values(status="registered", registered_at=func.now())
                .on_conflict_do_nothing(),
                tickets,
            )
        without_ticket = [device.device_id for device in ordered if not device.has_ticket]
        await connection.execute(
            delete(Ticket).where(
                Ticket.event_id == event_id,
                Ticket.device_id.in_(without_ticket),
                Ticket.code.startswith(TICKET_PREFIX),
            )
        )
    return schemas.ProvisionResult(devices=len(ordered))


def _puppets():
    return (
        select(
            Device.id,
            Device.label,
            PuppetTarget.lat,
            PuppetTarget.lon,
            func.coalesce(PuppetTarget.sequence, 0).label("sequence"),
            Device.notify_sequence,
        )
        .outerjoin(PuppetTarget, PuppetTarget.device_id == Device.id)
        .where(Device.puppet)
        .order_by(Device.created_at, Device.id)
    )


def _puppet(row) -> schemas.Puppet:
    target = None if row.lat is None else schemas.Coordinates(lat=row.lat, lon=row.lon)
    return schemas.Puppet.of(
        device_id=row.id,
        label=row.label,
        target=target,
        sequence=row.sequence,
        notify_sequence=row.notify_sequence,
    )


async def list_puppets(engine: AsyncEngine) -> schemas.PuppetList:
    async with engine.connect() as connection:
        return schemas.PuppetList(
            puppets=[_puppet(row) for row in await connection.execute(_puppets())]
        )


async def move_puppet(
    engine: AsyncEngine, device_id: UUID, target: schemas.Coordinates
) -> schemas.Puppet:
    place = {"lat": target.lat, "lon": target.lon}
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        known = select(Device.id).where(Device.id == device_id, Device.puppet)
        if await connection.scalar(known) is None:
            raise not_found("Marioneta")
        await connection.execute(
            insert(PuppetTarget)
            .values(device_id=device_id, sequence=1, **place)
            .on_conflict_do_update(
                index_elements=[PuppetTarget.device_id],
                set_={**place, "sequence": PuppetTarget.sequence + 1},
            )
        )
        row = (await connection.execute(_puppets().where(Device.id == device_id))).one()
    return _puppet(row)


async def notify_puppet(engine: AsyncEngine, device_id: UUID) -> schemas.Puppet:
    """Cere o notificare de activare. Serverul doar numără; puntea telefonului face restul."""
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        # O singură instrucțiune: două cereri simultane se așteaptă pe rând și nu pierd nimic.
        counted = await connection.execute(
            update(Device)
            .where(Device.id == device_id, Device.puppet)
            .values(notify_sequence=Device.notify_sequence + 1)
        )
        if counted.rowcount == 0:
            raise not_found("Marioneta")
        row = (await connection.execute(_puppets().where(Device.id == device_id))).one()
    return _puppet(row)


async def reset(engine: AsyncEngine) -> None:
    """Golește seara. Telefoanele reale își păstrează înregistrarea, biletul și preferințele.

    Agentul o ia de la capăt cu modul ales de om și cu regulile organizatorului. Numerele
    comenzilor și ale deciziilor (`sequence`, `revision`) merg mai departe, nu de la unu. După
    commit, fluxul live anunță golirea cu un `operations_updated` (`live.announce_reset`).
    """
    virtual = select(Device.id).where(Device.virtual).scalar_subquery()
    evening = (LocationEvent, SensorReading, QueueReading, PuppetTarget, ClockAnchor)
    # Acțiunile se șterg înaintea deciziilor lor.
    agent = (OperationsSnapshot, SimulationCommand, AgentDecisionAction, AgentDecision)
    async with engine.begin() as connection:
        await evening_lock.emptying(connection)
        for table in (*evening, *agent, SituationProblem):
            await connection.execute(delete(table))
        # Pauza și ultimele momente erau ale serii golite; `mode` rămâne. Doar un rând care avea
        # ceva de golit se schimbă, deci doar el primește un `updated_at` nou, pe ceasul real.
        cleared = ("paused_code", "paused_message", "last_decision_at", "last_heartbeat_at")
        await connection.execute(
            update(AgentState)
            .where(or_(*(getattr(AgentState, name).is_not(None) for name in cleared)))
            .values(**dict.fromkeys(cleared), updated_at=func.now())
        )
        await connection.execute(delete(Preference).where(Preference.device_id.in_(virtual)))
        await connection.execute(delete(Ticket).where(Ticket.code.startswith(TICKET_PREFIX)))
        await connection.execute(
            update(Ticket)
            .where(Ticket.device_id.in_(virtual))
            .values(device_id=None, status="issued", registered_at=None)
        )
        await connection.execute(delete(Device).where(Device.virtual))
    # După commit: panourile deschise recitesc tabloul golit.
    await live.announce_reset(engine)
