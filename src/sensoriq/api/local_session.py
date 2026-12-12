"""Échange et révocation des sessions locales."""

from __future__ import annotations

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
        401: problem_documentation("Jeton de lancement absent, déjà consommé ou invalide."),
    },
)
def exchange_launch_token(
    payload: LaunchTokenExchange,
    request: Request,
) -> Response:
    """Échange le jeton de lancement à usage unique contre un cookie distinct."""
    manager = request.app.state.local_session_manager
    session_token = manager.exchange(payload.token)
    if session_token is None:
        raise ApiProblemError(401, "auth.launch_invalid")

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.set_cookie(
        key=LAUNCH_COOKIE_NAME,
        value=session_token,
        max_age=manager.absolute_timeout_seconds,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/api/v1",
    )
    return response


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def close_local_session(request: Request) -> Response:
    """Révoque la session courante et efface le cookie du navigateur."""
    session_token = request.cookies.get(LAUNCH_COOKIE_NAME)
    if isinstance(session_token, str):
        request.app.state.local_session_manager.revoke(session_token)

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        key=LAUNCH_COOKIE_NAME,
        httponly=True,
        samesite="strict",
        secure=False,
        path="/api/v1",
    )
    return response
