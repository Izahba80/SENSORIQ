"""Routes de création et de consultation des espaces."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from sensoriq.api.dependencies import get_current_owner_id, get_metadata_store
from sensoriq.api.problems import ApiProblemError, ProblemDetails
from sensoriq.application.metadata_store import (
    MetadataStore,
    WorkspaceNameConflictError,
    WorkspaceOwnerNotFoundError,
)
from sensoriq.application.workspaces import (
    WorkspaceView,
    create_owned_workspace,
    list_owned_workspaces,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["espaces"])


def _problem_documentation(description: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {
            "application/problem+json": {
                "schema": ProblemDetails.model_json_schema(),
            }
        },
    }


PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: _problem_documentation("Identité absente ou invalide."),
    409: _problem_documentation("Un espace porte déjà ce nom."),
    422: _problem_documentation("Requête invalide."),
}


class WorkspaceCreate(BaseModel):
    """Données explicites requises pour créer un espace."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1)
    description: str | None
    retention_policy: dict[str, object]
    settings: dict[str, object]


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
    responses={401: PROBLEM_RESPONSES[401]},
)
def list_workspaces(
    owner_id: Annotated[UUID, Depends(get_current_owner_id)],
    store: Annotated[MetadataStore, Depends(get_metadata_store)],
) -> tuple[WorkspaceView, ...]:
    """Liste les espaces du seul propriétaire authentifié."""
    return list_owned_workspaces(store, owner_id)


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
