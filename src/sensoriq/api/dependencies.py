"""Dépendances HTTP résolues par l'application ou remplacées dans les tests."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from fastapi import Request

from sensoriq.api.problems import ApiProblemError
from sensoriq.application.metadata_store import MetadataStore


def get_metadata_store(request: Request) -> MetadataStore:
    """Récupère le port installé par la racine de composition."""
    return cast(MetadataStore, request.app.state.metadata_store)


def get_current_owner_id() -> UUID:
    """Refuse l'accès tant que l'adaptateur d'authentification n'est pas configuré."""
    raise ApiProblemError(401, "auth.required")
