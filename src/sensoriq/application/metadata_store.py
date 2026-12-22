"""Port de persistance des métadonnées, indépendant des bases de données."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.user import User
from sensoriq.domain.workspace import Workspace

DEFAULT_WORKSPACE_PAGE_SIZE = 50


class WorkspaceNameConflictError(Exception):
    """Un espace de ce nom existe déjà pour ce propriétaire."""


class WorkspaceOwnerNotFoundError(Exception):
    """Le propriétaire demandé n'existe pas dans le dépôt."""


class MetadataStoreUnavailableError(Exception):
    """Le stockage est temporairement indisponible."""


class MetadataStore(Protocol):
    """Opérations de persistance nécessaires au bootstrap et aux espaces."""

    def create_user(self, user: User) -> None:
        """Enregistre un utilisateur."""
        ...

    def get_user_by_id(self, user_id: UUID) -> User | None:
        """Recherche un utilisateur par identifiant stable."""
        ...

    def get_user_by_username(self, username: str) -> User | None:
        """Recherche un utilisateur par identifiant de compte."""
        ...

    def create_workspace_with_audit_event(
        self,
        workspace: Workspace,
        event: AuditEvent,
    ) -> None:
        """Enregistre un espace et son événement d'audit dans une transaction."""
        ...

    def list_workspaces(
        self,
        owner_id: UUID,
        *,
        limit: int = DEFAULT_WORKSPACE_PAGE_SIZE,
        offset: int = 0,
    ) -> tuple[Workspace, ...]:
        """Liste les espaces du propriétaire avec pagination facultative."""
        ...

    def append_audit_event(self, event: AuditEvent) -> None:
        """Ajoute un événement au journal d'audit immuable."""
        ...
