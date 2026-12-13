from typing import Annotated

from fastapi import Depends, Query
from fastapi.responses import StreamingResponse

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.errors import not_found
from festflow.services import agent_state, decisions
from festflow.services.figures import require_event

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


# --- Deciziile: fiecare rută trece întâi deciziile la zi (`decisions.tick`) ---


@router.get(
    "/events/{event_id}/agent/decisions",
    operation_id="listDecisions",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def list_decisions(
    event_id: schemas.Slug,
    engine: Engine,
    after_revision: Annotated[int, Query(ge=0)] = None,
    status: schemas.DecisionStatus = None,
    limit: Annotated[int, Query(ge=1, le=200)] = None,
) -> schemas.DecisionList:
    await decisions.tick_quietly(engine, event_id)
    return await decisions.list_decisions(engine, event_id, after_revision, status, limit)


@router.get(
    "/events/{event_id}/agent/decisions/{decision_id}",
    operation_id="getDecision",
    responses=errors(404),
    response_model_exclude_none=True,
)
async def get_decision(
    event_id: schemas.Slug, decision_id: schemas.Uuid, engine: Engine
) -> schemas.Decision:
    await decisions.tick_quietly(engine, event_id)
    return await decisions.get_decision(engine, event_id, decision_id)


@router.post(
    "/events/{event_id}/agent/decisions/{decision_id}/accept",
    operation_id="acceptDecision",
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def accept_decision(
    event_id: schemas.Slug, decision_id: schemas.Uuid, engine: Engine
) -> schemas.Decision:
    await decisions.tick_quietly(engine, event_id)
    return await decisions.accept(engine, event_id, decision_id)


@router.post(
    "/events/{event_id}/agent/decisions/{decision_id}/reject",
    operation_id="rejectDecision",
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def reject_decision(
    event_id: schemas.Slug, decision_id: schemas.Uuid, engine: Engine
) -> schemas.Decision:
    await decisions.tick_quietly(engine, event_id)
    return await decisions.reject(engine, event_id, decision_id)


@router.post(
    "/events/{event_id}/agent/decisions/{decision_id}/undo",
    operation_id="undoDecision",
    responses=errors(404, 409, 422),
    response_model_exclude_none=True,
)
async def undo_decision(
    event_id: schemas.Slug, decision_id: schemas.Uuid, engine: Engine
) -> schemas.Decision:
    await decisions.tick_quietly(engine, event_id)
    return await decisions.undo(engine, event_id, decision_id)


# --- Chatul: doar citire; logica stă în `services/agent_chat.py` ---


async def _known_event(event_id: schemas.Slug, engine: Engine) -> None:
    """Un eveniment necunoscut dă 404 înaintea verificării corpului (422)."""
    async with engine.connect() as connection:
        await require_event(connection, event_id)


@router.post(
    "/events/{event_id}/agent/chat",
    operation_id="chatWithAgent",
    response_class=StreamingResponse,
    dependencies=[Depends(_known_event)],
    responses={
        200: {
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
            "description": "Flux deschis; se închide după `done` sau `error`.",
        },
        **errors(404, 422),
        503: {"model": schemas.Error, "description": "Serviciul cerut nu este disponibil acum."},
    },
)
async def chat_with_agent(
    event_id: schemas.Slug, body: schemas.ChatRequest, engine: Engine
) -> StreamingResponse:
    # Importat aici: cu agentul oprit, pornirea API-ului nu atinge nimic din chat sau din model.
    from festflow.services import agent_chat

    return await agent_chat.respond(engine, event_id, body.messages)
