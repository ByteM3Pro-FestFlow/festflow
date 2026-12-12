"""Rutele `/v1` din contract: învelișuri subțiri peste `festflow.services`."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncEngine

from festflow import schemas
from festflow.auth import require_token


def _engine(request: Request) -> AsyncEngine:
    return request.app.state.engine


Engine = Annotated[AsyncEngine, Depends(_engine)]

ERRORS = {
    401: "Tokenul lipsește sau este greșit.",
    404: "Resursa nu există.",
    409: "Cererea intră în conflict cu starea existentă.",
    422: "Cererea nu respectă schema.",
}


def errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    return {
        status: {"model": schemas.Error, "description": ERRORS[status]}
        for status in (401, *statuses)
    }


def v1_router(tag: str) -> APIRouter:
    return APIRouter(prefix="/v1", tags=[tag], dependencies=[Depends(require_token)])
