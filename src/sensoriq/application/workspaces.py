"""Cas d'usage et représentation applicative des espaces."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sensoriq.application.identifiers import new_id
from sensoriq.application.metadata_store import DEFAULT_WORKSPACE_PAGE_SIZE, MetadataStore
from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.workspace import Workspace


@dataclass(frozen=True)
class WorkspaceView:
    """Projection d'un espace destinée aux adaptateurs entrants."""

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    state: str
    retention_policy: dict[str, object]
    settings: dict[str, object]
    created_at: datetime
    updated_at: datetime


def list_owned_workspaces(
    store: MetadataStore,
    owner_id: UUID,
    *,
    limit: int = DEFAULT_WORKSPACE_PAGE_SIZE,
    offset: int = 0,
) -> tuple[WorkspaceView, ...]:
    """Liste les espaces du propriétaire, avec pagination facultative."""
    return tuple(
        _to_view(workspace)
        for workspace in store.list_workspaces(owner_id, limit=limit, offset=offset)
    )


def create_owned_workspace(
    store: MetadataStore,
    owner_id: UUID,
    *,
    name: str,
    description: str | None,
    retention_policy: dict[str, object],
    settings: dict[str, object],
) -> WorkspaceView:
    """Crée un espace pour le propriétaire fourni, sans valeur métier implicite."""
    now = datetime.now(UTC)
    workspace = Workspace(
        id=new_id(),
        owner_id=owner_id,
        name=name,
        description=description,
        state="active",
        retention_policy=retention_policy,
        settings=settings,
        created_at=now,
        updated_at=now,
    )
    audit_event = AuditEvent(
        id=new_id(),
        ts=now,
        actor=f"user:{owner_id}",
        workspace_id=workspace.id,
        action="workspace.created",
        resource_kind="workspace",
        resource_id=str(workspace.id),
        outcome="success",
        context=None,
    )
    store.create_workspace_with_audit_event(workspace, audit_event)
    return _to_view(workspace)


def _to_view(workspace: Workspace) -> WorkspaceView:
    return WorkspaceView(
        id=workspace.id,
        owner_id=workspace.owner_id,
        name=workspace.name,
        description=workspace.description,
        state=workspace.state,
        retention_policy=workspace.retention_policy,
        settings=workspace.settings,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
    )
