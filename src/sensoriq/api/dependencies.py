"""Dépendances HTTP résolues par l'application ou remplacées dans les tests."""

from __future__ import annotations

import hmac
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
    """Authentifie le propriétaire local avec le jeton du lancement courant."""
    provided_token = request.cookies.get(LAUNCH_COOKIE_NAME)
    expected_token = getattr(request.app.state, "launch_token", None)
    owner_id = getattr(request.app.state, "local_owner_id", None)
    if (
        not isinstance(provided_token, str)
        or not provided_token.isascii()
        or not isinstance(expected_token, str)
        or not expected_token.isascii()
        or not hmac.compare_digest(provided_token, expected_token)
        or not isinstance(owner_id, UUID)
    ):
        raise ApiProblemError(401, "auth.required")

    owner = get_metadata_store(request).get_user_by_username("local-owner")
    if owner is None or owner.id != owner_id:
        raise ApiProblemError(401, "auth.required")
    if owner.state != "active":
        raise ApiProblemError(403, "auth.account_inactive")
    return owner_id
