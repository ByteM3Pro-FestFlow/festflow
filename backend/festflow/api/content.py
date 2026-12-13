from datetime import date

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import content

router = v1_router("continut")


@router.get(
    "/events", operation_id="listEvents", responses=errors(), response_model_exclude_none=True
)
async def list_events(engine: Engine) -> schemas.EventList:
    return await content.list_events(engine)


@router.get(
    "/events/{event_id}",
    operation_id="getEvent",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_event(event_id: schemas.Slug, engine: Engine) -> schemas.Event:
    return await content.get_event(engine, event_id)


@router.get(
    "/events/{event_id}/lineup",
    operation_id="getLineup",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_lineup(
    event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.Lineup:
    return await content.get_lineup(engine, event_id, evening)


@router.get(
    "/events/{event_id}/zones",
    operation_id="getZones",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_zones(event_id: schemas.Slug, engine: Engine) -> schemas.ZoneCollection:
    return await content.get_zones(engine, event_id)


@router.get(
    "/events/{event_id}/pois",
    operation_id="getPois",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_pois(
    event_id: schemas.Slug,
    engine: Engine,
    category: schemas.PoiCategory = None,
    zone_id: schemas.Slug = None,
) -> schemas.PoiCollection:
    return await content.get_pois(engine, event_id, category, zone_id)
