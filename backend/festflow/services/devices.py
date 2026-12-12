"""Telefoane, bilete și preferințe."""

from uuid import UUID

from sqlalchemy import case, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from festflow import schemas
from festflow.errors import ApiError, not_found
from festflow.models import Device, Event, Performance, Preference, Ticket
from festflow.services import evening_lock


async def register_device(
    engine: AsyncEngine, device_id: UUID, registration: schemas.DeviceRegistration
) -> schemas.Device:
    values = {"virtual": registration.virtual, "label": registration.label}
    statement = (
        insert(Device)
        .values(id=device_id, **values)
        .on_conflict_do_update(
            index_elements=[Device.id],
            # Aplicația de pe un iPhone mutat de punte se declară telefon real la fiecare pornire.
            # Pozițiile lui rămân însă simulate, deci rămâne marionetă, virtual și cu numele din
            # panou până la golirea serii; altfel ar dispărea de pe hartă la fiecare înregistrare.
            set_={
                "virtual": case((Device.puppet, True), else_=registration.virtual),
                "label": case((Device.puppet, Device.label), else_=registration.label),
            },
        )
        .returning(Device.id, Device.virtual, Device.puppet, Device.label, Device.created_at)
    )
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        row = (await connection.execute(statement)).one()
    return schemas.Device.of(
        device_id=row.id,
        virtual=row.virtual,
        puppet=row.puppet,
        label=row.label,
        created_at=row.created_at,
    )


async def _require_device(connection: AsyncConnection, device_id: UUID) -> None:
    if not await connection.scalar(select(exists().where(Device.id == device_id))):
        raise not_found("Telefonul")


async def _require_event(connection: AsyncConnection, event_id: str) -> None:
    if not await connection.scalar(select(exists().where(Event.id == event_id))):
        raise not_found("Evenimentul")


async def register_ticket(engine: AsyncEngine, device_id: UUID, code: str) -> schemas.Ticket:
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        await _require_device(connection, device_id)
        # Condiția din UPDATE face ca, din două telefoane simultane, doar unul să ia biletul.
        await connection.execute(
            update(Ticket)
            .where(Ticket.code == code, Ticket.device_id.is_(None))
            .values(device_id=device_id, status="registered", registered_at=func.now())
        )
        ticket = (
            await connection.execute(select(Ticket.__table__).where(Ticket.code == code))
        ).one_or_none()
    if ticket is None:
        raise not_found("Biletul")
    if ticket.device_id != device_id:
        raise ApiError(409, "ticket_taken", "Biletul este deja înregistrat pe alt telefon.")
    return schemas.Ticket(
        code=ticket.code,
        event_id=ticket.event_id,
        device_id=ticket.device_id,
        status=ticket.status,
        registered_at=ticket.registered_at,
    )


async def get_preferences(
    engine: AsyncEngine, device_id: UUID, event_id: str
) -> schemas.Preferences:
    async with engine.connect() as connection:
        await _require_device(connection, device_id)
        await _require_event(connection, event_id)
        row = (
            await connection.execute(
                select(Preference.favorite_artist_ids, Preference.updated_at).where(
                    Preference.device_id == device_id, Preference.event_id == event_id
                )
            )
        ).one_or_none()
    if row is None:
        return schemas.Preferences(device_id=device_id, event_id=event_id, favorite_artist_ids=[])
    return schemas.Preferences(
        device_id=device_id,
        event_id=event_id,
        favorite_artist_ids=row.favorite_artist_ids,
        updated_at=row.updated_at,
    )


async def set_preferences(
    engine: AsyncEngine, device_id: UUID, event_id: str, artist_ids: list[str]
) -> schemas.Preferences:
    async with engine.begin() as connection:
        await evening_lock.writing(connection)
        await _require_device(connection, device_id)
        await _require_event(connection, event_id)
        known = await connection.scalars(
            select(Performance.artist_id)
            .where(Performance.event_id == event_id, Performance.artist_id.in_(artist_ids))
            .distinct()
        )
        unknown = set(artist_ids) - set(known)
        if unknown:
            raise ApiError(
                422, "unknown_artist", f"Nu sunt în program: {', '.join(sorted(unknown))}."
            )
        values = {"favorite_artist_ids": artist_ids, "updated_at": func.now()}
        updated_at = await connection.scalar(
            insert(Preference)
            .values(device_id=device_id, event_id=event_id, **values)
            .on_conflict_do_update(
                index_elements=[Preference.device_id, Preference.event_id], set_=values
            )
            .returning(Preference.updated_at)
        )
    return schemas.Preferences(
        device_id=device_id,
        event_id=event_id,
        favorite_artist_ids=artist_ids,
        updated_at=updated_at,
    )
