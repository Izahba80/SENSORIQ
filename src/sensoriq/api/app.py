"""Composition de l'application HTTP sans dépendance d'adaptateur."""

from __future__ import annotations

import time
from importlib.resources import files
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.middleware.base import RequestResponseEndpoint
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sensoriq import __version__
from sensoriq.api.dependencies import LAUNCH_COOKIE_NAME
from sensoriq.api.local_session import router as local_session_router
from sensoriq.api.problems import install_problem_handlers, problem_response
from sensoriq.api.session_manager import LocalSessionManager
from sensoriq.api.workspaces import router as workspaces_router
from sensoriq.application.metadata_store import MetadataStore

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
        "frame-ancestors 'none'; form-action 'self'"
    ),
}


class HealthResponse(BaseModel):
    """État de vie minimal, sans détail d'infrastructure."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


def _local_authority(authority: str) -> tuple[str, int | None] | None:
    if not authority or authority != authority.strip():
        return None
    try:
        parsed = urlsplit(f"//{authority}")
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.hostname not in LOCAL_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
        or port not in (None, 8000)
    ):
        return None
    return parsed.hostname, port


def _origin_authority(origin: str) -> tuple[str, int | None] | None:
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return None
    if parsed.scheme != "http" or parsed.path or parsed.query or parsed.fragment:
        return None
    return _local_authority(parsed.netloc)


class RequestBodyLimitMiddleware:
    """Limite le corps JSON de création d'espace sans affecter les imports futurs."""

    def __init__(self, app: ASGIApp, *, max_body_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"] != "/api/v1/workspaces"
        ):
            await self.app(scope, receive, send)
            return

        content_lengths = [
            value for name, value in scope.get("headers", []) if name.lower() == b"content-length"
        ]
        if content_lengths:
            normalized_lengths: list[bytes] = []
            for raw_value in content_lengths:
                for candidate in raw_value.split(b","):
                    value = candidate.strip(b" \\t")
                    if not value or not value.isdigit():
                        await self._reject(
                            scope,
                            receive,
                            send,
                            status=400,
                            code="request.content_length_invalid",
                        )
                        return
                    normalized_lengths.append(value.lstrip(b"0") or b"0")

            if len(set(normalized_lengths)) != 1:
                await self._reject(
                    scope,
                    receive,
                    send,
                    status=400,
                    code="request.content_length_invalid",
                )
                return

            declared_length = normalized_lengths[0]
            maximum_length = str(self.max_body_bytes).encode("ascii")
            if len(declared_length) > len(maximum_length) or (
                len(declared_length) == len(maximum_length) and declared_length > maximum_length
            ):
                await self._reject(scope, receive, send)
                return

        received_bytes = 0

        async def receive_limited() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_body_bytes:
                    raise _RequestBodyTooLargeError
            return message

        try:
            await self.app(scope, receive_limited, send)
        except _RequestBodyTooLargeError:
            await self._reject(scope, receive, send)

    async def _reject(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
        *,
        status: int = 413,
        code: str = "request.body_too_large",
    ) -> None:
        response = problem_response(status, code)
        for header, value in SECURITY_HEADERS.items():
            response.headers[header] = value
        await response(scope, receive, send)


class _RequestBodyTooLargeError(Exception):
    """Signal interne : le corps dépasse la limite configurée."""


class RequestCorrelationMiddleware:
    """Associe un identifiant isolé à chaque requête HTTP."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        correlation_id = str(uuid4())
        state = scope.setdefault("state", {})
        state["correlation_id"] = correlation_id
        tokens = structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

        async def send_with_correlation(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"x-correlation-id"
                ]
                headers.append((b"x-correlation-id", correlation_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation)
        finally:
            structlog.contextvars.reset_contextvars(**tokens)


def create_app(
    metadata_store: MetadataStore,
    *,
    launch_token: str | None = None,
    local_owner_id: UUID | None = None,
    web_root: Path | None = None,
    session_idle_timeout_seconds: int = 1800,
    session_absolute_timeout_seconds: int = 43200,
) -> FastAPI:
    """Construit l'API autour du port fourni par la racine de composition."""
    app = FastAPI(
        title="SensorIQ API",
        version=__version__,
        description="API versionnée de SensorIQ Next.",
        # Les pages Swagger/ReDoc par défaut chargent scripts et styles depuis des CDN publics.
        # Le schéma OpenAPI reste local. Ces pages désactivées préservent le mode hors ligne.
        docs_url=None,
        redoc_url=None,
    )
    app.state.metadata_store = metadata_store
    app.state.local_session_manager = LocalSessionManager(
        launch_token,
        idle_timeout_seconds=session_idle_timeout_seconds,
        absolute_timeout_seconds=session_absolute_timeout_seconds,
    )
    app.state.local_owner_id = local_owner_id
    install_problem_handlers(app)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, error: Exception) -> Response:
        structlog.get_logger(__name__).error(
            "http.unhandled_exception",
            error_type=type(error).__name__,
            method=request.method,
            path=request.url.path,
            correlation_id=request.state.correlation_id,
        )
        response = problem_response(500, "http.internal_error")
        response.headers["X-Correlation-ID"] = request.state.correlation_id
        for header, value in SECURITY_HEADERS.items():
            response.headers[header] = value
        return response

    app.include_router(workspaces_router)
    app.include_router(local_session_router)

    @app.middleware("http")
    async def enforce_local_request_security(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        host_header = request.headers.get("host")
        host = None if host_header is None else _local_authority(host_header)
        origin_header = request.headers.get("origin")
        if host is None:
            response: Response = problem_response(400, "request.host_invalid")
        elif origin_header is not None and _origin_authority(origin_header) != host:
            response = problem_response(403, "request.origin_invalid")
        else:
            response = await call_next(request)
        session_id = getattr(request.state, "session_id", None)
        session_token = request.cookies.get(LAUNCH_COOKIE_NAME)
        if isinstance(session_id, str) and isinstance(session_token, str):
            # Établir les échéances après le traitement de la route. Les timestamps
            # absolus empêchent la latence réseau de prolonger la session côté client.
            response_time_ms = time.time_ns() // 1_000_000
            session_status = request.app.state.local_session_manager.status(session_token)
            if session_status is not None and session_status.session_id == session_id:
                response.headers["X-SensorIQ-Session-Id"] = session_status.session_id
                response.headers["X-SensorIQ-Session-Idle-Expires-At"] = str(
                    response_time_ms + int(session_status.idle_remaining_seconds * 1000)
                )
                response.headers["X-SensorIQ-Session-Absolute-Expires-At"] = str(
                    response_time_ms + int(session_status.absolute_remaining_seconds * 1000)
                )
        for header, value in SECURITY_HEADERS.items():
            response.headers[header] = value
        return response

    # Placé à l'extérieur du middleware HTTP pour couvrir toutes les réponses normales.
    # Le gestionnaire 500 ajoute lui-même l'en-tête car ServerErrorMiddleware est extérieur.
    app.add_middleware(RequestBodyLimitMiddleware, max_body_bytes=256 * 1024)
    app.add_middleware(RequestCorrelationMiddleware)

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    static_root = web_root or Path(str(files("sensoriq").joinpath("_web")))
    index_path = static_root / "index.html"
    assets_path = static_root / "assets"
    app.state.web_available = index_path.is_file() and assets_path.is_dir()
    if app.state.web_available:
        app.mount(
            "/assets",
            StaticFiles(directory=str(assets_path)),
            name="web-assets",
        )

        @app.get("/", include_in_schema=False)
        def web_index() -> FileResponse:
            return FileResponse(index_path)

    return app
