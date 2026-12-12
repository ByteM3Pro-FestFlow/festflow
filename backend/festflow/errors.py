"""Toate erorile ies în forma `Error` din contract: `code` pentru program, `message` pentru om."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"{what} nu există.")


def _response(status: int, code: str, message: str) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
    return JSONResponse({"code": code, "message": message}, status_code=status, headers=headers)


async def _api_error(_: Request, error: ApiError) -> JSONResponse:
    return _response(error.status, error.code, error.message)


async def _invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
    if request.method == "GET":
        # Un id sau o seară scrise greșit nu pot exista; la citiri, contractul nu are 422.
        return _response(404, "not_found", "Resursa nu există.")
    problems = error.errors()
    # Doar locul și motivul, fără valoarea primită.
    details = "; ".join(
        f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}" for problem in problems[:5]
    )
    return _response(422, "invalid", f"Cererea nu respectă schema. {details}")


async def _http_error(_: Request, error: HTTPException) -> JSONResponse:
    if error.status_code == 400:
        # FastAPI răspunde 400 când corpul nu se poate decoda; contractul are un singur cod, 422.
        return _response(422, "invalid", "Corpul cererii nu poate fi citit.")
    code = {404: "not_found", 405: "method_not_allowed"}.get(error.status_code, "error")
    return _response(error.status_code, code, str(error.detail))


def install(app: FastAPI) -> None:
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(HTTPException, _http_error)
