"""Entité utilisateur sans dépendance d'infrastructure."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

UserState = Literal["active", "disabled", "locked"]


@dataclass(frozen=True)
class User:
    """Utilisateur persistant ; aucun secret en clair n'est stocké."""

    id: UUID
    username: str
    password_hash: str | None
    state: UserState
    locale: str
    created_at: datetime
    updated_at: datetime
