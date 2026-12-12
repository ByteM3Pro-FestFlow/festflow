"""Serverul MCP de la /mcp: unelte subțiri peste aceleași servicii ca REST."""

import hmac
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.types import Receive, Scope, Send

from festflow import config
from festflow.services import system

log = logging.getLogger(__name__)

PATH = "/mcp"

INSTRUCTIONS = (
    "FestFlow transformă locația telefoanelor de la un festival în date agregate pentru "
    "organizatori. Folosește doar cifrele întoarse de unelte. Dacă o unealtă spune că nu "
    "există date, spune asta și nu estima."
)


def build_server(engine: AsyncEngine, redis: Redis) -> MCPServer:
    server = MCPServer(
        "festflow",
        title="FestFlow",
        instructions=INSTRUCTIONS,
        # Fluxurile de abonare nu se închid singure și ar bloca oprirea serverului.
        subscriptions=False,
        # SDK-ul configurează logging-ul întregului proces; WARNING este nivelul implicit din Python.
        log_level="WARNING",
    )

    @server.tool(
        title="Calitatea datelor",
        description=(
            "Spune dacă sistemul FestFlow funcționează (baza de date și Redis) și dacă există "
            "date despre vizitatori din care se pot calcula cifre. Apeleaz-o înainte de a "
            "răspunde la întrebări despre ocupare, timp petrecut, sosiri sau prognoză."
        ),
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )
    async def get_data_quality() -> system.DataQuality:
        return await system.get_data_quality(engine, redis)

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
        self.token = token.encode()

    def _allows(self, scope: Scope) -> bool:
        if not self.token:
            # Se ajunge aici doar în mediul local; vezi install().
            return True
        scheme, _, value = Headers(scope=scope).get("authorization", "").partition(" ")
        # Starlette decodează antetele ca latin-1; compare_digest cere octeți pentru non-ASCII.
        given = value.strip().encode("latin-1")
        return scheme.lower() == "bearer" and hmac.compare_digest(given, self.token)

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
    server = build_server(app.state.engine, app.state.redis)
    app.state.mcp = server.streamable_http_app(
        streamable_http_path=PATH,
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(),
    )
    async with server.session_manager.run():
        yield
