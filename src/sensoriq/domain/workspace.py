"""Entité espace de travail et ses états."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

WorkspaceState = Literal["active", "archived", "deleting"]


@dataclass(frozen=True)
class Workspace:
    """Espace appartenant à un utilisateur."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    state: WorkspaceState
    retention_policy: dict[str, object]
    settings: dict[str, object]
    created_at: datetime
    updated_at: datetime
