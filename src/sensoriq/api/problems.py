"""Erreurs HTTP au format RFC 9457."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

if TYPE_CHECKING:
    from collections.abc import Mapping


class ProblemDetails(BaseModel):
    """Corps commun des erreurs exposées par l'API."""

    model_config = ConfigDict(extra="forbid")

    type: str
    title: str
    status: int
    code: str
    parameters: dict[str, object]


class ApiProblemError(Exception):
    """Erreur applicative traduite à la frontière HTTP."""

    def __init__(
        self,
        status: int,
        code: str,
        parameters: Mapping[str, object] | None = None,
    ) -> None:
        self.status = status
        self.code = code
        self.parameters = dict(parameters or {})
        super().__init__(code)


def problem_documentation(description: str) -> dict[str, Any]:
    """Construit la réponse RFC 9457 à déclarer dans OpenAPI."""
    return {
        "description": description,
        "content": {
            "application/problem+json": {
                "schema": ProblemDetails.model_json_schema(),
            }
        },
    }


def problem_response(
    status: int,
    code: str,
    parameters: Mapping[str, object] | None = None,
) -> JSONResponse:
    body = ProblemDetails(
        type=f"urn:sensoriq:problem:{code}",
        title=HTTPStatus(status).phrase,
        status=status,
        code=code,
        parameters=dict(parameters or {}),
    )
    headers = {"WWW-Authenticate": 'SensorIQ realm="local"'} if status == 401 else None
    return JSONResponse(
        status_code=status,
        content=body.model_dump(mode="json"),
        media_type="application/problem+json",
        headers=headers,
    )


def _validation_parameters(error: RequestValidationError) -> dict[str, object]:
    fields = [
        {
            "field": ".".join(str(part) for part in detail["loc"]),
            "reason": "invalid",
        }
        for detail in error.errors()
    ]
    return {"fields": fields}


def install_problem_handlers(app: FastAPI) -> None:
    """Installe les traductions d'erreurs connues à la frontière HTTP."""

    @app.exception_handler(ApiProblemError)
    async def handle_api_problem(_request: Request, error: ApiProblemError) -> JSONResponse:
        return problem_response(error.status, error.code, error.parameters)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        return problem_response(
            422,
            "request.validation_failed",
            _validation_parameters(error),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _request: Request,
        error: StarletteHTTPException,
    ) -> JSONResponse:
        if error.status_code == 404:
            code = "http.not_found"
        elif error.status_code == 405:
            code = "http.method_not_allowed"
        else:
            code = "http.error"
        response = problem_response(error.status_code, code)
        for header, value in (error.headers or {}).items():
            response.headers[header] = value
        return response
