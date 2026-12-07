"""Événement d'audit immuable."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

AuditOutcome = Literal["success", "denied", "error"]


@dataclass(frozen=True)
class AuditEvent:
    """Entrée d'audit sans secret ni contenu scientifique."""

    id: UUID
    ts: datetime
    actor: str
    workspace_id: UUID | None
    action: str
    resource_kind: str | None
    resource_id: str | None
    outcome: AuditOutcome
    context: dict[str, object] | None
