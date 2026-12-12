from datetime import date

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import devices, figures

router = v1_router("dispozitive")


@router.put(
    "/devices/{device_id}",
    operation_id="registerDevice",
    responses=errors(422),
    response_model_exclude_none=True,
)
async def register_device(
    device_id: schemas.Uuid, body: schemas.DeviceRegistration, engine: Engine
) -> schemas.Device:
    return await devices.register_device(engine, device_id, body)


@router.post(
    "/devices/{device_id}/tickets",
    operation_id="registerTicket",
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def register_ticket(
    device_id: schemas.Uuid, body: schemas.TicketRegistration, engine: Engine
) -> schemas.Ticket:
    return await devices.register_ticket(engine, device_id, body.code)


@router.get(
    "/devices/{device_id}/events/{event_id}/preferences",
    operation_id="getPreferences",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_preferences(
    device_id: schemas.Uuid, event_id: schemas.Slug, engine: Engine
) -> schemas.Preferences:
    return await devices.get_preferences(engine, device_id, event_id)


@router.put(
    "/devices/{device_id}/events/{event_id}/preferences",
    operation_id="setPreferences",
    responses=errors(404, 422),
    response_model_exclude_none=True,
)
async def set_preferences(
    device_id: schemas.Uuid, event_id: schemas.Slug, body: schemas.PreferencesUpdate, engine: Engine
) -> schemas.Preferences:
    return await devices.set_preferences(engine, device_id, event_id, body.favorite_artist_ids)


@router.get(
    "/devices/{device_id}/events/{event_id}/stats",
    operation_id="getVisitorStats",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_visitor_stats(
    device_id: schemas.Uuid, event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.VisitorStats:
    return await figures.get_visitor_stats(engine, device_id, event_id, evening)
