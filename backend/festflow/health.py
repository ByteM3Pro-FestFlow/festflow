from fastapi import APIRouter, Request, Response

from festflow.services import system

router = APIRouter()


# Endpoint operațional, în afara contractului din contracts/.
@router.get("/health", include_in_schema=False)
async def health(request: Request, response: Response) -> dict[str, str]:
    result = await system.get_system_status(request.app.state.engine, request.app.state.redis)
    if result.status != "ok":
        response.status_code = 503
    return result.model_dump()
