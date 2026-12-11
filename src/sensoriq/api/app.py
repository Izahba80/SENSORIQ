"""Composition de l'application HTTP sans dépendance d'adaptateur."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict
from starlette.middleware.base import RequestResponseEndpoint

from sensoriq import __version__
from sensoriq.api.local_session import router as local_session_router
from sensoriq.api.problems import install_problem_handlers, problem_response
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


class RequestCorrelationMiddleware:
    """Associe un identifiant isolé à chaque requête HTTP."""

    def __init__(self, app: object) -> None:
        self.app = app

    async def __call__(self, scope: object, receive: object, send: object) -> None:
        if not isinstance(scope, dict) or scope.get("type") != "http":
            await self.app(scope, receive, send)  # type: ignore[operator]
            return

        correlation_id = str(UUID(int=__import__("uuid").uuid4().int))
        state = scope.setdefault("state", {})
        state["correlation_id"] = correlation_id
        tokens = structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

        async def send_with_correlation(message: dict[str, object]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers", []))
                if not any(name.lower() == b"x-correlation-id" for name, _ in headers):
                    headers.append((b"x-correlation-id", correlation_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)  # type: ignore[operator]

        try:
            await self.app(scope, receive, send_with_correlation)  # type: ignore[operator]
        finally:
            structlog.contextvars.reset_contextvars(**tokens)


def create_app(
    metadata_store: MetadataStore,
    *,
    launch_token: str | None = None,
    local_owner_id: UUID | None = None,
    web_root: Path | None = None,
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
    app.state.launch_token = launch_token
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
        for header, value in SECURITY_HEADERS.items():
            response.headers[header] = value
        return response

    # Placé à l'extérieur du middleware HTTP pour couvrir toutes les réponses normales.
    # Le gestionnaire 500 ajoute lui-même l'en-tête car ServerErrorMiddleware est extérieur.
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
