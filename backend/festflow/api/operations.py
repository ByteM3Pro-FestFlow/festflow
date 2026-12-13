from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import gate_staffing, operations, situation

router = v1_router("operatiuni")


@router.get(
    "/events/{event_id}/operations",
    operation_id="getOperations",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_operations(event_id: schemas.Slug, engine: Engine) -> schemas.Operations:
    return await operations.get_operations(engine, event_id)


@router.get(
    "/events/{event_id}/gate-staffing",
    operation_id="getGateStaffing",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_gate_staffing(event_id: schemas.Slug, engine: Engine) -> schemas.GateStaffing:
    return await gate_staffing.get_gate_staffing(engine, event_id)


@router.get(
    "/events/{event_id}/situation",
    operation_id="getSituation",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_situation(event_id: schemas.Slug, engine: Engine) -> schemas.Situation:
    return await situation.evaluate(engine, event_id)
