from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import ingestion

router = v1_router("ingestie")


@router.post(
    "/location-events",
    operation_id="ingestLocationEvents",
    responses=errors(422),
    response_model_exclude_none=True,
)
async def ingest_location_events(
    batch: schemas.LocationEventBatch, engine: Engine
) -> schemas.IngestResult:
    return await ingestion.ingest_location_events(engine, batch.events)


@router.post(
    "/sensor-readings",
    operation_id="ingestSensorReadings",
    responses=errors(422),
    response_model_exclude_none=True,
)
async def ingest_sensor_readings(
    batch: schemas.SensorReadingBatch, engine: Engine
) -> schemas.IngestResult:
    return await ingestion.ingest_sensor_readings(engine, batch.readings)


@router.post(
    "/queue-readings",
    operation_id="postQueueReadings",
    responses=errors(422),
    response_model_exclude_none=True,
)
async def post_queue_readings(
    batch: schemas.QueueReadingBatch, engine: Engine
) -> schemas.IngestResult:
    return await ingestion.ingest_queue_readings(engine, batch.readings)
