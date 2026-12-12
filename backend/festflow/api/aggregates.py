from datetime import date

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import data_quality, figures, forecast

router = v1_router("agregate")


@router.get(
    "/events/{event_id}/occupancy",
    operation_id="getOccupancy",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_occupancy(
    event_id: schemas.Slug, engine: Engine, zone_id: schemas.Slug = None
) -> schemas.Occupancy:
    return await figures.get_occupancy(engine, event_id, zone_id)


@router.get(
    "/events/{event_id}/dwell",
    operation_id="getDwell",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_dwell(
    event_id: schemas.Slug,
    engine: Engine,
    evening: date = None,
    zone_id: schemas.Slug = None,
    audience: schemas.AudienceScope = None,
) -> schemas.Dwell:
    return await figures.get_dwell(engine, event_id, evening, zone_id, audience or "all")


@router.get(
    "/events/{event_id}/visitor-split",
    operation_id="getVisitorSplit",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_visitor_split(
    event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.VisitorSplit:
    return await figures.get_visitor_split(engine, event_id, evening)


@router.get(
    "/events/{event_id}/sensors",
    operation_id="getSensorCounts",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_sensor_counts(
    event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.SensorCounts:
    return await figures.get_sensor_counts(engine, event_id, evening)


@router.get(
    "/events/{event_id}/queues",
    operation_id="getQueues",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_queues(event_id: schemas.Slug, engine: Engine) -> schemas.Queues:
    return await figures.get_queues(engine, event_id)


@router.get(
    "/events/{event_id}/data-quality",
    operation_id="getDataQuality",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_data_quality(event_id: schemas.Slug, engine: Engine) -> schemas.DataQuality:
    return await data_quality.get_data_quality(engine, event_id)


# --- Prognoză ---


@router.get(
    "/events/{event_id}/arrivals",
    operation_id="getArrivals",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_arrivals(
    event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.Arrivals:
    return await forecast.get_arrivals(engine, event_id, evening)


@router.get(
    "/events/{event_id}/approach-rings",
    operation_id="getApproachRings",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_approach_rings(
    event_id: schemas.Slug, engine: Engine, evening: date = None
) -> schemas.ApproachRings:
    return await forecast.get_approach_rings(engine, event_id, evening)


@router.get(
    "/events/{event_id}/forecast",
    operation_id="getForecast",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_forecast(
    event_id: schemas.Slug, engine: Engine, evening: date = None, artist_id: schemas.Slug = None
) -> schemas.Forecast:
    return await forecast.get_forecast(engine, event_id, evening, artist_id)
