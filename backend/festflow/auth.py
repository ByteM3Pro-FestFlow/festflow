"""Tokenul fix al demo-ului, același pentru API și pentru /mcp (`contracts/README.md`, „Acces”)."""

import hmac
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from festflow import config
from festflow.errors import ApiError


def token_matches(given: str, token: str) -> bool:
    # Starlette decodează antetele ca latin-1; compare_digest cere octeți pentru non-ASCII.
    return bool(token) and hmac.compare_digest(given.strip().encode("latin-1"), token.encode())


bearer = HTTPBearer(scheme_name="bearerAuth", auto_error=False)


def require_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    if not config.API_TOKEN and config.IS_LOCAL:
        return
    # Pe un server fără token configurat nu trece nimeni, deci API-ul nu rămâne deschis din greșeală.
    if credentials is None or not token_matches(credentials.credentials, config.API_TOKEN):
        raise ApiError(401, "unauthorized", "Tokenul lipsește sau este greșit.")
