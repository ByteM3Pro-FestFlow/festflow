"""Serverul MCP de la /mcp: unelte subțiri peste aceleași servicii ca REST."""

import inspect
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.utilities.func_metadata import func_metadata
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from festflow import config, schemas
from festflow.auth import token_matches
from festflow.errors import ApiError, not_found
from festflow.services import (
    agent_state,
    content,
    data_quality,
    decisions,
    figures,
    forecast,
    gate_staffing,
    operations,
    situation,
)

log = logging.getLogger(__name__)

PATH = "/mcp"

# Copie a `contracts/mcp/tools.json`, fiindcă imaginea Docker vede doar `backend/`;
# `tests/test_mcp_tools.py` cere să fie identică cu originalul.
CONTRACT = {
    tool["name"]: tool
    for tool in json.loads((Path(__file__).with_name("mcp_tools.json")).read_text())["tools"]
}

INSTRUCTIONS = (
    "FestFlow transformă locația telefoanelor de la un festival în date agregate pentru "
    "organizatori. Folosește doar cifrele întoarse de unelte. Dacă o unealtă spune că nu "
    "există date, spune asta și nu estima."
)

# Ca la REST (`errors._invalid_request`): la citiri, un argument greșit nu poate numi ceva ce există.
INVALID_ARGUMENT = not_found("Resursa").message


def build_server(engine: AsyncEngine) -> MCPServer:
    server = MCPServer(
        "festflow",
        title="FestFlow",
        instructions=INSTRUCTIONS,
        # Fluxurile de abonare nu se închid singure și ar bloca oprirea serverului.
        subscriptions=False,
        # SDK-ul configurează logging-ul întregului proces; WARNING este nivelul implicit din Python.
        log_level="WARNING",
    )

    async def event_or_demo(event_id: str | None) -> str:
        """Fără `event_id`, evenimentul demo: primul din `GET /v1/events`."""
        if event_id is not None:
            return event_id
        events = (await content.list_events(engine)).events
        if not events:
            raise not_found("Evenimentul")
        return events[0].event_id

    def read_tool(name: str) -> Callable[[Callable[..., Awaitable[Any]]], None]:
        """O unealtă de citire, cu numele, textele și schemele din contract.

        Funcția primește aceleași argumente ca ruta REST și întoarce ce întoarce serviciul ei;
        ieșirea este JSON-ul pe care l-ar trimite ruta, fără câmpurile lipsă.
        """
        spec = CONTRACT[name]

        def register(fn: Callable[..., Awaitable[Any]]) -> None:
            # Tipurile adevărate ale argumentelor, aceleași ca la REST, se verifică aici, ca un
            # argument greșit să dea mesajul REST, nu textul de validare al SDK-ului.
            arguments_model = func_metadata(fn, structured_output=False)

            async def call(**arguments: Any) -> dict[str, Any]:
                try:
                    valid = arguments_model.validate_arguments(arguments)
                except ValidationError as error:
                    raise ToolError(INVALID_ARGUMENT) from error
                try:
                    result = await fn(**valid)
                except ApiError as error:
                    raise ToolError(error.message) from error
                return result.model_dump(mode="json", exclude_none=True)

            # SDK-ul vede doar numele și valorile implicite; tipurile le verifică `call`.
            signature = inspect.signature(fn)
            loose = [
                parameter.replace(annotation=Any) for parameter in signature.parameters.values()
            ]
            call.__signature__ = signature.replace(  # ty: ignore[unresolved-attribute]
                parameters=loose, return_annotation=dict[str, Any]
            )
            hints = spec["annotations"]
            # MCPServer.add_tool nu întoarce unealta, iar schemele trebuie puse după înregistrare.
            tool = server._tool_manager.add_tool(
                call,
                name=name,
                title=spec["title"],
                description=spec["description"],
                annotations=ToolAnnotations(
                    read_only_hint=hints["readOnlyHint"],
                    idempotent_hint=hints["idempotentHint"],
                    open_world_hint=hints["openWorldHint"],
                ),
                meta=spec["_meta"],
            )
            # Schemele din contract, nu cele deduse din Python: clientul vede exact contractul.
            tool.parameters = spec["inputSchema"]
            tool.output_schema = spec["outputSchema"]

        return register

    @read_tool("get_live_occupancy")
    async def get_live_occupancy(
        event_id: schemas.Slug | None = None, zone_id: schemas.Slug | None = None
    ) -> schemas.Occupancy:
        return await figures.get_occupancy(engine, await event_or_demo(event_id), zone_id)

    @read_tool("get_dwell_stats")
    async def get_dwell_stats(
        event_id: schemas.Slug | None = None,
        evening: date | None = None,
        zone_id: schemas.Slug | None = None,
        audience: schemas.AudienceScope | None = None,
    ) -> schemas.Dwell:
        event = await event_or_demo(event_id)
        return await figures.get_dwell(engine, event, evening, zone_id, audience or "all")

    @read_tool("get_visitor_split")
    async def get_visitor_split(
        event_id: schemas.Slug | None = None, evening: date | None = None
    ) -> schemas.VisitorSplit:
        return await figures.get_visitor_split(engine, await event_or_demo(event_id), evening)

    @read_tool("get_arrival_forecast")
    async def get_arrival_forecast(
        event_id: schemas.Slug | None = None, evening: date | None = None
    ) -> schemas.Arrivals:
        return await forecast.get_arrivals(engine, await event_or_demo(event_id), evening)

    @read_tool("get_artist_forecast")
    async def get_artist_forecast(
        event_id: schemas.Slug | None = None,
        evening: date | None = None,
        artist_id: schemas.Slug | None = None,
    ) -> schemas.Forecast:
        event = await event_or_demo(event_id)
        return await forecast.get_forecast(engine, event, evening, artist_id)

    @read_tool("get_data_quality")
    async def get_data_quality(event_id: schemas.Slug | None = None) -> schemas.DataQuality:
        return await data_quality.get_data_quality(engine, await event_or_demo(event_id))

    @read_tool("get_pois")
    async def get_pois(
        event_id: schemas.Slug | None = None,
        category: schemas.PoiCategory | None = None,
        zone_id: schemas.Slug | None = None,
    ) -> schemas.PoiCollection:
        return await content.get_pois(engine, await event_or_demo(event_id), category, zone_id)

    # --- Agentul de operațiuni: doar citiri, ca pagina de supraveghere ---

    @read_tool("get_operations")
    async def get_operations(event_id: schemas.Slug | None = None) -> schemas.Operations:
        return await operations.get_operations(engine, await event_or_demo(event_id))

    @read_tool("get_gate_staffing")
    async def get_gate_staffing(event_id: schemas.Slug | None = None) -> schemas.GateStaffing:
        return await gate_staffing.get_gate_staffing(engine, await event_or_demo(event_id))

    @read_tool("get_situation")
    async def get_situation(event_id: schemas.Slug | None = None) -> schemas.Situation:
        return await situation.evaluate(engine, await event_or_demo(event_id))

    # Spre deosebire de rută, uneltele deciziilor nu cheamă `decisions.tick`: trecerea scrie
    # (expiră propuneri, eliberează angajați), iar MCP doar citește. Trecerea rulează oricum la
    # fiecare tablou primit, la fiecare rezultat de comandă și în bucla agentului.
    @read_tool("list_decisions")
    async def list_decisions(
        event_id: schemas.Slug | None = None,
        status: schemas.DecisionStatus | None = None,
        limit: Annotated[int, Field(ge=1, le=200)] | None = None,
    ) -> schemas.DecisionList:
        event = await event_or_demo(event_id)
        return await decisions.list_decisions(engine, event, None, status, limit)

    @read_tool("get_decision")
    async def get_decision(
        decision_id: schemas.Uuid, event_id: schemas.Slug | None = None
    ) -> schemas.Decision:
        return await decisions.get_decision(engine, await event_or_demo(event_id), decision_id)

    @read_tool("get_agent_state")
    async def get_agent_state(event_id: schemas.Slug | None = None) -> schemas.AgentState:
        event = await event_or_demo(event_id)
        async with engine.connect() as connection:
            return await agent_state.get(connection, event)

    @read_tool("list_policies")
    async def list_policies(event_id: schemas.Slug | None = None) -> schemas.PolicyList:
        event = await event_or_demo(event_id)
        async with engine.connect() as connection:
            return await agent_state.list_policies(connection, event)

    return server


def transport_security() -> TransportSecuritySettings:
    hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    # Doar browserele trimit Origin; apelurile fără el trec.
    origins = ["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"]
    if config.MCP_TOKEN:
        # Fără token, serverul răspunde doar local, chiar dacă laptopul stă în spatele unui tunel.
        # „api” este numele serviciului în rețeaua Docker.
        hosts += [config.API_PUBLIC_HOST, f"{config.API_PUBLIC_HOST}:*", "api:*"]
        origins += [f"https://{config.API_PUBLIC_HOST}", "https://claude.ai", "https://claude.com"]
    return TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins)


class McpEndpoint:
    """Trimite cererile la serverul MCP, doar cu `Authorization: Bearer <MCP_TOKEN>`.

    Este o clasă, nu o funcție, pentru că Starlette tratează funcțiile din rute ca
    handlere de cerere, nu ca aplicații ASGI.
    """

    def __init__(self, token: str) -> None:
        self.token = token

    def _allows(self, scope: Scope) -> bool:
        if not self.token:
            # Se ajunge aici doar în mediul local; vezi install().
            return True
        scheme, _, value = Headers(scope=scope).get("authorization", "").partition(" ")
        return scheme.lower() == "bearer" and token_matches(value, self.token)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._allows(scope):
            await scope["app"].state.mcp(scope, receive, send)
            return
        response = JSONResponse(
            {"error": "unauthorized"}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
        )
        await response(scope, receive, send)


def is_enabled() -> bool:
    return bool(config.MCP_TOKEN) or config.IS_LOCAL


def install(app: FastAPI) -> None:
    """Adaugă /mcp. Fără token, în afara mediului local, MCP rămâne oprit."""
    if not is_enabled():
        log.error("MCP este oprit: lipsește MCP_TOKEN. Restul API-ului pornește normal.")
        return
    # Route, nu mount: /mcp răspunde exact la adresa asta, fără „/” la final.
    app.router.routes.append(Route(PATH, endpoint=McpEndpoint(config.MCP_TOKEN), include_in_schema=False))


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[None]:
    """Ține pornit managerul de sesiuni MCP cât rulează aplicația."""
    if not is_enabled():
        yield
        return
    # Managerul se poate porni o singură dată, deci serverul se construiește la fiecare pornire.
    server = build_server(app.state.engine)
    app.state.mcp = server.streamable_http_app(
        streamable_http_path=PATH,
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(),
    )
    async with server.session_manager.run():
        yield
