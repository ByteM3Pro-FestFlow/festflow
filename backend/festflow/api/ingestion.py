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
