"""Dépendances HTTP résolues par l'application ou remplacées dans les tests."""

from __future__ import annotations

from typing import cast
from uuid import UUID

from fastapi import Request

from sensoriq.api.problems import ApiProblemError
from sensoriq.application.metadata_store import MetadataStore

LAUNCH_COOKIE_NAME = "sensoriq_launch"


def get_metadata_store(request: Request) -> MetadataStore:
    """Récupère le port installé par la racine de composition."""
    return cast(MetadataStore, request.app.state.metadata_store)


def get_current_owner_id(request: Request) -> UUID:
    """Authentifie le propriétaire local avec une session serveur non expirée."""
    provided_token = request.cookies.get(LAUNCH_COOKIE_NAME)
    owner_id = getattr(request.app.state, "local_owner_id", None)
    manager = request.app.state.local_session_manager
    if (
        not isinstance(provided_token, str)
        or not manager.authenticate(provided_token)
        or not isinstance(owner_id, UUID)
    ):
        raise ApiProblemError(401, "auth.required")
    return owner_id
