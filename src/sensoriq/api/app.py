"""Composition de l'application HTTP sans dépendance d'adaptateur."""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from sensoriq import __version__
from sensoriq.api.problems import install_problem_handlers
from sensoriq.api.workspaces import router as workspaces_router
from sensoriq.application.metadata_store import MetadataStore


class HealthResponse(BaseModel):
    """État de vie minimal, sans détail d'infrastructure."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"]


def create_app(metadata_store: MetadataStore) -> FastAPI:
    """Construit l'API autour du port fourni par la racine de composition."""
    app = FastAPI(
        title="SensorIQ API",
        version=__version__,
        description="API versionnée de SensorIQ Next.",
    )
    app.state.metadata_store = metadata_store
    install_problem_handlers(app)
    app.include_router(workspaces_router)

    @app.get("/health", response_model=HealthResponse, tags=["système"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    return app
