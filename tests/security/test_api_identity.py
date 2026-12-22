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

    def get_user_by_id(self, user_id: UUID) -> User | None:
        raise AssertionError(f"Accès inattendu pour {user_id}.")

    def get_user_by_username(self, username: str) -> User | None:
        raise AssertionError(f"Accès inattendu pour {username}.")

    def create_workspace(self, workspace: Workspace) -> None:
        raise AssertionError(f"Accès inattendu pour {workspace.id}.")

    def create_workspace_with_audit_event(
        self,
        workspace: Workspace,
        event: AuditEvent,
    ) -> None:
        raise AssertionError(f"Accès inattendu pour {workspace.id} / {event.id}.")

    def list_workspaces(
        self,
        owner_id: UUID,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[Workspace, ...]:
        raise AssertionError(f"Accès inattendu pour {owner_id}, limit={limit}, offset={offset}.")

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

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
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
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        forged_owner = client.post("/api/v1/workspaces", json=workspace_body)

    assert forged_owner.status_code == 422
    assert forged_owner.headers["content-type"] == "application/problem+json"
    assert forged_owner.json()["code"] == "request.validation_failed"


def test_local_request_guards_reject_untrusted_host_and_origin() -> None:
    app = create_app(UnusedMetadataStore())

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        invalid_host = client.get(
            "/api/v1/workspaces",
            headers={"host": "attacker.example"},
        )
        invalid_origin = client.get(
            "/api/v1/workspaces",
            headers={"origin": "http://attacker.example"},
        )
        mismatched_origin = client.get(
            "/api/v1/workspaces",
            headers={"origin": "http://localhost:8000"},
        )

    assert invalid_host.status_code == 400
    assert invalid_host.json()["code"] == "request.host_invalid"
    assert invalid_origin.status_code == 403
    assert invalid_origin.json()["code"] == "request.origin_invalid"
    assert mismatched_origin.status_code == 403
    assert mismatched_origin.json()["code"] == "request.origin_invalid"
    assert invalid_origin.headers["x-content-type-options"] == "nosniff"
    assert "access-control-allow-origin" not in invalid_origin.headers
    assert UUID(invalid_host.headers["x-correlation-id"])
    assert UUID(invalid_origin.headers["x-correlation-id"])
    assert invalid_host.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "host",
    [
        "localhost:8001",
        "localhost@attacker.example",
        "localhost/path",
        "localhost?query=1",
        "localhost:invalid",
    ],
)
def test_local_request_guard_rejects_malformed_or_nonlocal_hosts(host: str) -> None:
    app = create_app(UnusedMetadataStore())

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        response = client.get("/api/v1/workspaces", headers={"host": host})

    assert response.status_code == 400
    assert response.json()["code"] == "request.host_invalid"
    assert UUID(response.headers["x-correlation-id"])
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "origin",
    [
        "https://localhost:8000",
        "http://localhost:8001",
        "null",
        "http://localhost:8000/path",
        "http://user@localhost:8000",
        "http://localhost:8000?query=1",
    ],
)
def test_local_request_guard_rejects_invalid_origins(origin: str) -> None:
    app = create_app(UnusedMetadataStore())

    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        response = client.get("/api/v1/workspaces", headers={"origin": origin})

    assert response.status_code == 403
    assert response.json()["code"] == "request.origin_invalid"
    assert UUID(response.headers["x-correlation-id"])
    assert response.headers["x-content-type-options"] == "nosniff"
