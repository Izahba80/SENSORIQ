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
    """Authentifie le propriétaire et expose des échéances non sensibles à la réponse."""
    provided_token = request.cookies.get(LAUNCH_COOKIE_NAME)
    owner_id = getattr(request.app.state, "local_owner_id", None)
    manager = request.app.state.local_session_manager
    if (
        not isinstance(provided_token, str)
        or not manager.authenticate(provided_token)
        or not isinstance(owner_id, UUID)
    ):
        raise ApiProblemError(401, "auth.required")

    session_status = manager.status(provided_token)
    if session_status is None:
        raise ApiProblemError(401, "auth.required")

    owner = get_metadata_store(request).get_user_by_id(owner_id)
    if owner is None or owner.state != "active":
        manager.revoke(provided_token)
        raise ApiProblemError(403, "auth.identity_inactive")
    request.state.session_id = session_status.session_id
    request.state.session_idle_remaining_seconds = session_status.idle_remaining_seconds
    request.state.session_absolute_remaining_seconds = session_status.absolute_remaining_seconds
    return owner_id
