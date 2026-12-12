from fastapi import Request
from fastapi.responses import StreamingResponse

from festflow import schemas
from festflow.api import Engine, errors, v1_router
from festflow.services import clock, live

router = v1_router("live")


@router.get(
    "/events/{event_id}/live",
    operation_id="streamLive",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
            "description": "Flux deschis; rămâne deschis până îl închide clientul.",
        },
        **errors(404),
    },
)
async def stream_live(event_id: schemas.Slug, request: Request):
    hub = request.app.state.live
    # Odată pornit fluxul, un 404 nu mai poate fi trimis.
    await hub.require_event(event_id)
    return StreamingResponse(
        live.messages(hub, event_id),
        media_type="text/event-stream",
        # Altfel, un proxy ar aduna mesajele înainte să le trimită.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/clock", operation_id="getClock", responses=errors(), response_model_exclude_none=True
)
async def get_clock(engine: Engine) -> schemas.Clock:
    return await clock.get_clock(engine)
