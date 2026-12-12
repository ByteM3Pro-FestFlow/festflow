from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.errors import not_found
from festflow.services import agent_state

router = v1_router("agent")


@router.get(
    "/events/{event_id}/agent/mode",
    operation_id="getAgentState",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_agent_state(event_id: schemas.Slug, engine: Engine) -> schemas.AgentState:
    async with engine.connect() as connection:
        return await agent_state.get(connection, event_id)


@router.put(
    "/events/{event_id}/agent/mode",
    operation_id="setAgentMode",
    responses=errors(404, 422),
    response_model_exclude_none=True,
)
async def set_agent_mode(
    event_id: schemas.Slug, body: schemas.AgentModeUpdate, engine: Engine
) -> schemas.AgentState:
    return await agent_state.set_mode(engine, event_id, body.mode)


@router.get(
    "/events/{event_id}/agent/policies",
    operation_id="listPolicies",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def list_policies(event_id: schemas.Slug, engine: Engine) -> schemas.PolicyList:
    async with engine.connect() as connection:
        return await agent_state.list_policies(connection, event_id)


@router.post(
    "/events/{event_id}/agent/policies",
    operation_id="addPolicy",
    status_code=201,
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def add_policy(
    event_id: schemas.Slug, body: schemas.PolicyCreate, engine: Engine
) -> schemas.Policy:
    return await agent_state.add_policy(engine, event_id, body)


@router.delete(
    "/events/{event_id}/agent/policies/{policy_id}",
    operation_id="deletePolicy",
    status_code=204,
    responses=errors(404, 422),
)
async def delete_policy(event_id: schemas.Slug, policy_id: schemas.Uuid, engine: Engine) -> None:
    if not await agent_state.delete_policy(engine, event_id, policy_id):
        raise not_found("Regula")
