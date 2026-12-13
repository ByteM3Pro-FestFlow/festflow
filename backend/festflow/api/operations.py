from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import operations

router = v1_router("operatiuni")


@router.get(
    "/events/{event_id}/operations",
    operation_id="getOperations",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_operations(event_id: schemas.Slug, engine: Engine) -> schemas.Operations:
    return await operations.get_operations(engine, event_id)
