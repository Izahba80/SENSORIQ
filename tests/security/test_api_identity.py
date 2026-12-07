"""Tests de sécurité de l'absence d'identité authentifiée."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from sensoriq.api.app import create_app
from sensoriq.api.dependencies import get_current_owner_id
from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.user import User
from sensoriq.domain.workspace import Workspace

pytestmark = pytest.mark.security


class UnusedMetadataStore:
    """Port sentinelle qui échoue si une route non authentifiée l'appelle."""

    def create_user(self, user: User) -> None:
        raise AssertionError(f"Accès inattendu pour {user.username}.")

    def get_user_by_username(self, username: str) -> User | None:
        raise AssertionError(f"Accès inattendu pour {username}.")

    def create_workspace(self, workspace: Workspace) -> None:
        raise AssertionError(f"Accès inattendu pour {workspace.id}.")

    def list_workspaces(self, owner_id: UUID) -> tuple[Workspace, ...]:
        raise AssertionError(f"Accès inattendu pour {owner_id}.")

    def append_audit_event(self, event: AuditEvent) -> None:
        raise AssertionError(f"Accès inattendu pour {event.id}.")


def test_client_cannot_choose_owner_without_authenticated_identity() -> None:
    app = create_app(UnusedMetadataStore())
    workspace_body: dict[str, object] = {
        "name": "untrusted",
        "description": None,
        "retention_policy": {},
        "settings": {},
    }

    with TestClient(app) as client:
        listed = client.get(
            "/api/v1/workspaces", params={"owner_id": "00000000-0000-7000-8000-000000000001"}
        )
        created = client.post(
            "/api/v1/workspaces",
            params={"owner_id": "00000000-0000-7000-8000-000000000001"},
            json=workspace_body,
        )

    for response in (listed, created):
        assert response.status_code == 401
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == "auth.required"

    app.dependency_overrides[get_current_owner_id] = lambda: UUID(
        "00000000-0000-7000-8000-000000000001"
    )
    workspace_body["owner_id"] = "00000000-0000-7000-8000-000000000002"
    with TestClient(app) as client:
        forged_owner = client.post("/api/v1/workspaces", json=workspace_body)

    assert forged_owner.status_code == 422
    assert forged_owner.headers["content-type"] == "application/problem+json"
    assert forged_owner.json()["code"] == "request.validation_failed"
