import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import create_async_engine

from festflow import config, errors, mcp_server
from festflow.api import (
    agent,
    aggregates,
    content,
    devices,
    ingestion,
    live,
    operations,
    simulation,
)
from festflow.health import router as health_router
from festflow.services import gate_staffing, guardrails
from festflow.services.live import LiveHub

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.engine = create_async_engine(
        config.DATABASE_URL,
        pool_pre_ping=True,
        # Altfel, o eroare de bază de date ar scrie în loguri telefoane și coordonate.
        hide_parameters=True,
        # Compilarea JIT costă mai mult decât interogările scurte de aici.
        connect_args={"options": "-c jit=off"},
    )
    app.state.live = LiveHub(app.state.engine)
    app.state.redis = Redis.from_url(config.REDIS_URL)
    async with mcp_server.running(app):
        # Bucla agentului pornește doar cu AGENT_ENABLED; altfel nimic din ea nu se importă.
        app.state.agent_task = None
        if config.AGENT_ENABLED:
            from festflow.services import agent

            app.state.agent_task = agent.start(app)
        try:
            yield
        finally:
            if app.state.agent_task is not None:
                app.state.agent_task.cancel()
                await asyncio.gather(app.state.agent_task, return_exceptions=True)
    await app.state.redis.aclose()
    await app.state.engine.dispose()


# Cine deschide adresa în browser vede că API-ul merge, nu un 404.
async def root() -> dict[str, str]:
    return {"service": "FestFlow API", "health": "/health", "docs": "/docs"}


def drop_default_validation_errors(app: FastAPI) -> None:
    """FastAPI adaugă singur un 422 la citiri, dar acolo o cerere greșită primește 404."""
    export = app.openapi

    def openapi() -> dict[str, Any]:
        spec = export()
        for path in spec["paths"].values():
            if "get" in path:
                path["get"]["responses"].pop("422", None)
        for name in ("HTTPValidationError", "ValidationError"):
            spec["components"]["schemas"].pop(name, None)
        return spec

    app.openapi = openapi


def create_app() -> FastAPI:
    if not config.API_TOKEN and not config.IS_LOCAL:
        log.error("Lipsește MCP_TOKEN: toate apelurile /v1 primesc 401.")
    app = FastAPI(
        title="FestFlow API",
        version="0.1.0",
        lifespan=lifespan,
        # În spatele tunelului, redirecționarea ar trimite clientul, cu tot cu token, pe http://.
        redirect_slashes=False,
    )
    errors.install(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.WEB_ORIGINS,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.include_router(health_router)
    for module in (devices, content, ingestion, aggregates, operations, live, simulation, agent):
        app.include_router(module.router)
    app.add_api_route("/", root, include_in_schema=False)
    mcp_server.install(app)
    drop_default_validation_errors(app)
    return app


# O setare greșită a porților oprește pornirea cu un mesaj clar, nu dă 500 la fiecare cerere.
gate_staffing.server_settings()
# Limitele agentului se verifică tot la pornire: o setare `AGENT_*` greșită oprește aplicația.
guardrails.limits()

app = create_app()
