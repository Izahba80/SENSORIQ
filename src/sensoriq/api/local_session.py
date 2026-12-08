"""Échange du jeton de lancement contre le cookie de session locale."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from sensoriq.api.dependencies import LAUNCH_COOKIE_NAME
from sensoriq.api.problems import ApiProblemError, problem_documentation

router = APIRouter(prefix="/api/v1/local/session", tags=["session locale"])


class LaunchTokenExchange(BaseModel):
    """Jeton reçu dans le fragment local, jamais dans l'URL HTTP."""

    model_config = ConfigDict(extra="forbid", strict=True)

    token: str = Field(min_length=32, max_length=128)


@router.post(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        401: problem_documentation("Jeton de lancement absent ou invalide."),
    },
)
def exchange_launch_token(
    payload: LaunchTokenExchange,
    request: Request,
) -> Response:
    """Émet un cookie de session uniquement pour le jeton du processus courant."""
    expected_token = getattr(request.app.state, "launch_token", None)
    if (
        not isinstance(expected_token, str)
        or not expected_token.isascii()
        or not payload.token.isascii()
        or not hmac.compare_digest(payload.token, expected_token)
    ):
        raise ApiProblemError(401, "auth.launch_invalid")

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.set_cookie(
        key=LAUNCH_COOKIE_NAME,
        value=expected_token,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/api/v1",
    )
    return response
