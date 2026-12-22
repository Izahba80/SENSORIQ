"""Routes de création et de consultation des espaces."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from sensoriq.api.dependencies import get_current_owner_id, get_metadata_store
from sensoriq.api.problems import ApiProblemError, problem_documentation
from sensoriq.application.metadata_store import (
    MetadataStore,
    DEFAULT_WORKSPACE_PAGE_SIZE,
    MetadataStoreUnavailableError,
    WorkspaceNameConflictError,
    WorkspaceOwnerNotFoundError,
)
from sensoriq.application.workspaces import (
    WorkspaceView,
    create_owned_workspace,
    list_owned_workspaces,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["espaces"])


PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: problem_documentation("Identité absente ou invalide."),
    403: problem_documentation("Compte utilisateur désactivé ou verrouillé."),
    409: problem_documentation("Un espace porte déjà ce nom."),
    503: problem_documentation("Le stockage est temporairement indisponible."),
    422: problem_documentation("Requête invalide."),
    413: problem_documentation("Corps de requête trop volumineux."),
}


class WorkspaceCreate(BaseModel):
    """Données explicites requises pour créer un espace."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    description: str | None
    retention_policy: dict[str, object]
    settings: dict[str, object]

    @model_validator(mode="after")
    def validate_metadata_bounds(self) -> WorkspaceCreate:
        """Borne la taille et la complexité des objets de configuration."""
        for field_name in ("retention_policy", "settings"):
            value = getattr(self, field_name)
            try:
                encoded = json.dumps(
                    value,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            except (TypeError, ValueError) as error:
                raise ValueError("metadata must contain finite JSON values") from error
            if len(encoded) > 64 * 1024:
                raise ValueError("metadata object exceeds 64 KiB")

            pending: list[tuple[object, int]] = [(value, 1)]
            node_count = 0
            while pending:
                node, depth = pending.pop()
                node_count += 1
                if depth > 16 or node_count > 4096:
                    raise ValueError("metadata object is too complex")
                if isinstance(node, dict):
                    pending.extend((child, depth + 1) for child in node.values())
                elif isinstance(node, list):
                    pending.extend((child, depth + 1) for child in node)
        return self


class WorkspaceResponse(BaseModel):
    """Représentation publique d'un espace."""

    model_config = ConfigDict(from_attributes=True, strict=True)

    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    state: Literal["active", "archived", "deleting"]
    retention_policy: dict[str, object]
    settings: dict[str, object]
    created_at: datetime
    updated_at: datetime


@router.get(
    "",
    response_model=list[WorkspaceResponse],
    responses={401: PROBLEM_RESPONSES[401], 403: PROBLEM_RESPONSES[403]},
)
def list_workspaces(
    owner_id: Annotated[UUID, Depends(get_current_owner_id)],
    store: Annotated[MetadataStore, Depends(get_metadata_store)],
    limit: Annotated[int, Query(ge=1, le=100)] = DEFAULT_WORKSPACE_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> tuple[WorkspaceView, ...]:
    """Liste les espaces du propriétaire authentifié, 50 éléments par défaut."""
    return list_owned_workspaces(store, owner_id, limit=limit, offset=offset)


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=status.HTTP_201_CREATED,
    responses=PROBLEM_RESPONSES,
)
def create_workspace(
    payload: WorkspaceCreate,
    owner_id: Annotated[UUID, Depends(get_current_owner_id)],
    store: Annotated[MetadataStore, Depends(get_metadata_store)],
) -> WorkspaceView:
    """Crée un espace pour le propriétaire authentifié."""
    try:
        return create_owned_workspace(
            store,
            owner_id,
            name=payload.name,
            description=payload.description,
            retention_policy=payload.retention_policy,
            settings=payload.settings,
        )
    except WorkspaceNameConflictError as error:
        raise ApiProblemError(409, "workspace.name_taken", {"field": "name"}) from error
    except WorkspaceOwnerNotFoundError as error:
        raise ApiProblemError(401, "auth.identity_invalid") from error
    except MetadataStoreUnavailableError as error:
        raise ApiProblemError(503, "storage.temporarily_unavailable") from error
