"""Tests d'intégration de l'API avec un MetadataStore SQLite."""

from __future__ import annotations

import asyncio
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID

import pytest
import structlog
from alembic import command
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import URL, text
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Message, Receive, Scope, Send

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.api.app import RequestBodyLimitMiddleware, create_app
from sensoriq.api.dependencies import get_current_owner_id
from sensoriq.application.identifiers import new_id
from sensoriq.application.metadata_store import MetadataStoreUnavailableError
from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.user import User, UserState
from sensoriq.domain.workspace import Workspace

pytestmark = pytest.mark.integration
ALEMBIC_CONFIG = Path(__file__).resolve().parents[2] / "alembic.ini"
FIXED_TIME = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _create_store(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> SQLAlchemyMetadataStore:
    database_url = URL.create(
        "sqlite",
        database=str(tmp_path / "api.db"),
    ).render_as_string(hide_password=False)
    monkeypatch.setenv("SENSORIQ_DATABASE_URL", database_url)
    command.upgrade(Config(str(ALEMBIC_CONFIG)), "head")
    return SQLAlchemyMetadataStore.from_url(database_url)


def _user(username: str, *, state: UserState = "active") -> User:
    return User(
        id=new_id(),
        username=username,
        password_hash=None,
        state=state,
        locale="fr",
        created_at=FIXED_TIME,
        updated_at=FIXED_TIME,
    )


def _workspace(owner_id: UUID, name: str) -> Workspace:
    return Workspace(
        id=new_id(),
        owner_id=owner_id,
        name=name,
        description=None,
        state="active",
        retention_policy={"retention": "explicit"},
        settings={"timezone": "UTC"},
        created_at=FIXED_TIME,
        updated_at=FIXED_TIME,
    )


def _create_audited_workspace(
    store: SQLAlchemyMetadataStore,
    workspace: Workspace,
) -> None:
    store.create_workspace_with_audit_event(
        workspace,
        AuditEvent(
            id=new_id(),
            ts=workspace.created_at,
            actor=f"user:{workspace.owner_id}",
            workspace_id=workspace.id,
            action="workspace.created",
            resource_kind="workspace",
            resource_id=str(workspace.id),
            outcome="success",
            context=None,
        ),
    )


def _payload(name: str) -> dict[str, object]:
    return {
        "name": name,
        "description": None,
        "retention_policy": {"retention": "explicit"},
        "settings": {"timezone": "UTC"},
    }


def test_health_authentication_problems_and_openapi(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store)
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            health = client.get("/health")
            assert health.status_code == 200
            assert health.json() == {"status": "ok"}
            assert health.headers["cache-control"] == "no-store"
            assert health.headers["referrer-policy"] == "no-referrer"
            assert health.headers["x-content-type-options"] == "nosniff"
            assert health.headers["x-frame-options"] == "DENY"
            assert "default-src 'self'" in health.headers["content-security-policy"]
            assert "frame-ancestors 'none'" in health.headers["content-security-policy"]

            unauthorized = client.get("/api/v1/workspaces")
            assert unauthorized.status_code == 401
            assert unauthorized.headers["content-type"] == "application/problem+json"
            assert unauthorized.json()["code"] == "auth.required"
            assert unauthorized.json()["status"] == 401
            assert unauthorized.headers["www-authenticate"] == 'SensorIQ realm="local"'

            missing = client.get("/unknown")
            assert missing.status_code == 404
            assert missing.headers["content-type"] == "application/problem+json"
            assert missing.json()["code"] == "http.not_found"

            unsupported_method = client.patch("/health")
            assert unsupported_method.status_code == 405
            assert unsupported_method.headers["content-type"] == "application/problem+json"
            assert unsupported_method.json()["code"] == "http.method_not_allowed"
            assert "GET" in unsupported_method.headers["allow"]

            # Les pages interactives FastAPI utilisent des CDN publics par défaut.
            # SensorIQ doit rester utilisable hors ligne.
            docs = client.get("/docs")
            redoc = client.get("/redoc")
            assert docs.status_code == 404
            assert redoc.status_code == 404
            assert client.get("/openapi.json").status_code == 200

            schema = client.get("/openapi.json").json()
            workspace_path = schema["paths"]["/api/v1/workspaces"]
            assert "get" in workspace_path
            assert "post" in workspace_path
            assert "post" in schema["paths"]["/api/v1/local/session"]
            assert (
                "application/problem+json" in workspace_path["post"]["responses"]["422"]["content"]
            )
            problem_schema = workspace_path["post"]["responses"]["409"]["content"][
                "application/problem+json"
            ]["schema"]
            assert "type" in problem_schema["properties"]
            assert "code" in problem_schema["properties"]
    finally:
        store.close()


def test_serves_the_compiled_package_bundle_when_available(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store)
    if not app.state.web_available:
        store.close()
        pytest.skip("Le bundle web n'est pas construit.")

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            index = client.get("/")
            favicon = client.get("/assets/favicon.svg")

        assert index.status_code == 200
        assert 'href="/assets/favicon.svg"' in index.text
        assert favicon.status_code == 200
        assert "<svg" in favicon.text
    finally:
        store.close()


def test_workspace_routes_only_read_and_create_for_injected_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("owner")
    other_owner = _user("other-owner")
    other_workspace = _workspace(other_owner.id, "private")
    store.create_user(owner)
    store.create_user(other_owner)
    _create_audited_workspace(store, other_workspace)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            created = client.post("/api/v1/workspaces", json=_payload("owned"))
            assert created.status_code == 201
            assert created.json()["owner_id"] == str(owner.id)
            assert created.json()["name"] == "owned"
            assert created.json()["retention_policy"] == {"retention": "explicit"}
            with store._engine.connect() as connection:
                audit_event = connection.execute(
                    text(
                        "SELECT actor, action, outcome, resource_id "
                        "FROM audit_event WHERE resource_id = :resource_id"
                    ),
                    {"resource_id": created.json()["id"]},
                ).one()
            assert audit_event == (
                f"user:{owner.id}",
                "workspace.created",
                "success",
                created.json()["id"],
            )

            listed = client.get("/api/v1/workspaces")
            assert [workspace["name"] for workspace in listed.json()] == ["owned"]

            duplicate = client.post("/api/v1/workspaces", json=_payload("owned"))
            assert duplicate.status_code == 409
            assert duplicate.headers["content-type"] == "application/problem+json"
            assert duplicate.json()["code"] == "workspace.name_taken"

            app.dependency_overrides[get_current_owner_id] = lambda: other_owner.id
            other_list = client.get("/api/v1/workspaces")
            assert [workspace["name"] for workspace in other_list.json()] == ["private"]
    finally:
        store.close()


def test_workspace_list_pagination_is_optional_bounded_and_stable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("pagination-owner")
    store.create_user(owner)
    first = _workspace(owner.id, "first")
    second = _workspace(owner.id, "second")
    _create_audited_workspace(store, first)
    _create_audited_workspace(store, second)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            complete = client.get("/api/v1/workspaces")
            first_page = client.get("/api/v1/workspaces", params={"limit": 1})
            second_page = client.get(
                "/api/v1/workspaces",
                params={"limit": 1, "offset": 1},
            )
            offset_only = client.get("/api/v1/workspaces", params={"offset": 1})
            invalid_limit = client.get("/api/v1/workspaces", params={"limit": 0})
            excessive_limit = client.get("/api/v1/workspaces", params={"limit": 101})
            invalid_offset = client.get("/api/v1/workspaces", params={"offset": -1})

        expected = (
            [first.name, second.name]
            if (
                first.created_at,
                str(first.id),
            )
            < (second.created_at, str(second.id))
            else [second.name, first.name]
        )
        assert complete.status_code == 200
        assert [item["name"] for item in complete.json()] == expected
        assert [item["name"] for item in first_page.json()] == expected[:1]
        assert [item["name"] for item in second_page.json()] == expected[1:]
        assert [item["name"] for item in offset_only.json()] == expected[1:]
        for response in (invalid_limit, excessive_limit, invalid_offset):
            assert response.status_code == 422
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["code"] == "request.validation_failed"
    finally:
        store.close()


def test_workspace_list_defaults_to_fifty_items(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("default-page-owner")
    store.create_user(owner)
    for index in range(51):
        _create_audited_workspace(store, _workspace(owner.id, f"item-{index:02d}"))
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            default_page = client.get("/api/v1/workspaces")
            explicit_large_page = client.get(
                "/api/v1/workspaces",
                params={"limit": 100},
            )

        assert default_page.status_code == 200
        assert len(default_page.json()) == 50
        assert explicit_large_page.status_code == 200
        assert len(explicit_large_page.json()) == 51
    finally:
        store.close()


def test_workspace_creation_enforces_body_and_metadata_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("bounded-workspace-owner")
    store.create_user(owner)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            oversized_body = client.post(
                "/api/v1/workspaces",
                content=b" " * (256 * 1024 + 1),
                headers={"content-type": "application/json"},
            )

            oversized_metadata_payload = _payload("oversized-metadata")
            oversized_metadata_payload["settings"] = {"blob": "x" * (64 * 1024)}
            oversized_metadata = client.post(
                "/api/v1/workspaces",
                json=oversized_metadata_payload,
            )

            deeply_nested: dict[str, object] = {"leaf": True}
            for _ in range(16):
                deeply_nested = {"nested": deeply_nested}
            complex_metadata_payload = _payload("complex-metadata")
            complex_metadata_payload["settings"] = deeply_nested
            complex_metadata = client.post(
                "/api/v1/workspaces",
                json=complex_metadata_payload,
            )

        assert oversized_body.status_code == 413
        assert oversized_body.headers["content-type"] == "application/problem+json"
        assert oversized_body.json()["code"] == "request.body_too_large"
        assert UUID(oversized_body.headers["x-correlation-id"])
        assert oversized_body.headers["x-content-type-options"] == "nosniff"
        assert oversized_metadata.status_code == 422
        assert oversized_metadata.json()["code"] == "request.validation_failed"
        assert complex_metadata.status_code == 422
        assert complex_metadata.json()["code"] == "request.validation_failed"
    finally:
        store.close()


def test_request_body_limit_handles_streamed_body_without_content_length() -> None:
    async def exercise(path: str, chunks: tuple[bytes, ...]) -> int:
        messages = iter(
            [
                {
                    "type": "http.request",
                    "body": chunk,
                    "more_body": index < len(chunks) - 1,
                }
                for index, chunk in enumerate(chunks)
            ]
        )
        sent: list[Message] = []

        async def receive() -> Message:
            return next(messages)

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(scope: Scope, receive: Receive, send: Send) -> None:
            while True:
                message = await receive()
                if not message.get("more_body", False):
                    break
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": [(b"host", b"localhost")],
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 12345),
            "root_path": "",
        }
        middleware = RequestBodyLimitMiddleware(downstream, max_body_bytes=3)
        await middleware(scope, receive, send)
        return int(
            next(message["status"] for message in sent if message["type"] == "http.response.start")
        )

    async def run() -> tuple[int, int]:
        limited_route = await exercise("/api/v1/workspaces", (b"ab", b"cd"))
        unrelated_route = await exercise("/api/v1/datasets/import", (b"abcd",))
        return limited_route, unrelated_route

    assert asyncio.run(run()) == (413, 204)


@pytest.mark.parametrize("state", ["disabled", "locked"])
def test_inactive_local_owner_cannot_use_an_authenticated_session(
    state: UserState,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("local-owner", state=state)
    store.create_user(owner)
    launch_token = secrets.token_urlsafe(32)
    app = create_app(
        store,
        launch_token=launch_token,
        local_owner_id=owner.id,
    )

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            exchanged = client.post(
                "/api/v1/local/session",
                json={"token": launch_token},
            )
            denied = client.get("/api/v1/workspaces")
            revoked = client.get("/api/v1/workspaces")

        assert exchanged.status_code == 204
        assert denied.status_code == 403
        assert revoked.status_code == 401
        assert denied.headers["content-type"] == "application/problem+json"
        assert denied.json()["code"] == "auth.identity_inactive"
    finally:
        store.close()


def test_launch_token_authenticates_the_persisted_local_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("local-owner")
    store.create_user(owner)
    launch_token = secrets.token_urlsafe(32)
    app = create_app(
        store,
        launch_token=launch_token,
        local_owner_id=owner.id,
    )

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            missing = client.get("/api/v1/workspaces")
            incorrect = client.post(
                "/api/v1/local/session",
                json={"token": "x" * 43},
            )
            exchanged = client.post(
                "/api/v1/local/session",
                json={"token": launch_token},
            )
            session_token = client.cookies.get("sensoriq_launch")
            reused = client.post(
                "/api/v1/local/session",
                json={"token": launch_token},
            )
            authenticated = client.get(
                "/api/v1/workspaces",
                headers={"origin": "http://127.0.0.1:8000"},
            )
            logged_out = client.delete("/api/v1/local/session")
            client.cookies.set(
                "sensoriq_launch",
                session_token or "",
                domain="127.0.0.1",
                path="/api/v1",
            )
            after_logout = client.get("/api/v1/workspaces")

        assert missing.status_code == 401
        assert incorrect.status_code == 401
        assert incorrect.json()["code"] == "auth.launch_invalid"
        assert incorrect.headers["www-authenticate"] == 'SensorIQ realm="local"'
        assert exchanged.status_code == 204
        assert reused.status_code == 401
        assert reused.json()["code"] == "auth.launch_invalid"
        cookie = exchanged.headers["set-cookie"].lower()
        assert "httponly" in cookie
        assert "samesite=strict" in cookie
        assert "path=/api/v1" in cookie
        assert "max-age=43200" in cookie
        assert session_token is not None
        assert session_token != launch_token
        assert authenticated.status_code == 200
        assert authenticated.json() == []
        assert authenticated.headers["x-sensoriq-session-id"]
        now_ms = time.time_ns() // 1_000_000
        assert int(authenticated.headers["x-sensoriq-session-idle-expires-at"]) > now_ms
        assert int(authenticated.headers["x-sensoriq-session-absolute-expires-at"]) > now_ms
        assert logged_out.status_code == 204
        assert "max-age=0" in logged_out.headers["set-cookie"].lower()
        assert after_logout.status_code == 401
    finally:
        store.close()


def test_serves_compiled_web_bundle_without_changing_api_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    web_root = tmp_path / "web"
    assets_root = web_root / "assets"
    assets_root.mkdir(parents=True)
    (web_root / "index.html").write_text(
        '<html><script src="/assets/app.js"></script></html>',
        encoding="utf-8",
    )
    (assets_root / "app.js").write_text("console.log('SensorIQ');", encoding="utf-8")
    app = create_app(store, web_root=web_root)

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            index = client.get("/")
            asset = client.get("/assets/app.js")
            unauthorized = client.get("/api/v1/workspaces")
            missing = client.get("/not-found")

        assert index.status_code == 200
        assert "/assets/app.js" in index.text
        assert asset.status_code == 200
        assert asset.text == "console.log('SensorIQ');"
        assert unauthorized.status_code == 401
        assert unauthorized.headers["content-type"] == "application/problem+json"
        assert missing.status_code == 404
        assert missing.headers["content-type"] == "application/problem+json"
    finally:
        store.close()


def test_correlation_id_is_unique_and_bound_for_each_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store)

    @app.get("/test/correlation")
    def correlation() -> dict[str, str]:
        correlation_id = structlog.contextvars.get_contextvars().get("correlation_id")
        assert isinstance(correlation_id, str)
        return {"correlation_id": correlation_id}

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            first = client.get("/test/correlation")
            second = client.get("/test/correlation")

        assert first.status_code == 200
        assert second.status_code == 200
        first_id = UUID(first.headers["x-correlation-id"])
        second_id = UUID(second.headers["x-correlation-id"])
        assert first_id != second_id
        assert first.json()["correlation_id"] == str(first_id)
        assert second.json()["correlation_id"] == str(second_id)
    finally:
        store.close()


def test_unexpected_exception_returns_safe_problem_and_security_headers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store)

    @app.get("/test/unexpected-error")
    def unexpected_error() -> None:
        raise RuntimeError("sensitive internal diagnostic")

    try:
        with TestClient(
            app,
            base_url="http://127.0.0.1:8000",
            raise_server_exceptions=False,
        ) as client:
            response = client.get("/test/unexpected-error")

        assert response.status_code == 500
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == "http.internal_error"
        assert response.json()["status"] == 500
        assert "sensitive internal diagnostic" not in response.text
        assert UUID(response.headers["x-correlation-id"])
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    finally:
        store.close()


def test_invalid_workspace_request_returns_problem_without_echoing_input(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("owner")
    store.create_user(owner)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            invalid_payload = _payload("bad")
            invalid_payload["name"] = 42
            response = client.post("/api/v1/workspaces", json=invalid_payload)

            assert response.status_code == 422
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["code"] == "request.validation_failed"
            assert response.json()["parameters"]["fields"][0]["field"] == "body.name"
            assert response.json()["parameters"] == {
                "fields": [{"field": "body.name", "reason": "invalid"}]
            }
    finally:
        store.close()


def test_workspace_creation_returns_503_when_storage_is_temporarily_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("storage-unavailable-owner")
    store.create_user(owner)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    def unavailable(_workspace: Workspace, _event: AuditEvent) -> None:
        raise MetadataStoreUnavailableError

    monkeypatch.setattr(store, "create_workspace_with_audit_event", unavailable)
    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            response = client.post("/api/v1/workspaces", json=_payload("temporary"))
            assert response.status_code == 503
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["code"] == "storage.temporarily_unavailable"
            assert response.json()["status"] == 503
            assert "locked" not in response.text.casefold()
            schema = client.get("/openapi.json").json()
            assert "503" in schema["paths"]["/api/v1/workspaces"]["post"]["responses"]
    finally:
        store.close()


def test_uncommon_http_error_preserves_problem_contract_and_headers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store)

    @app.get("/test/teapot")
    def teapot() -> None:
        raise StarletteHTTPException(
            status_code=418,
            detail="internal detail must not be exposed",
            headers={"X-Example-Policy": "preserved"},
        )

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            response = client.get("/test/teapot")

        assert response.status_code == 418
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == "http.error"
        assert response.json()["status"] == 418
        assert response.headers["x-example-policy"] == "preserved"
        assert "internal detail must not be exposed" not in response.text
    finally:
        store.close()


def test_expired_session_between_authentication_and_status_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("expiry-race-owner")
    store.create_user(owner)
    app = create_app(store, local_owner_id=owner.id)

    class ExpiredBetweenChecks:
        def authenticate(self, _token: str) -> bool:
            return True

        def status(self, _token: str) -> None:
            return None

    app.state.local_session_manager = ExpiredBetweenChecks()

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            client.cookies.set("sensoriq_launch", "expired-at-boundary", path="/api/v1")
            response = client.get("/api/v1/workspaces")

        assert response.status_code == 401
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == "auth.required"
    finally:
        store.close()


@pytest.mark.parametrize("non_finite", ["NaN", "Infinity", "-Infinity"])
def test_workspace_metadata_rejects_non_finite_json_numbers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    non_finite: str,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("non-finite-metadata-owner")
    store.create_user(owner)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        # Envoyer les tokens JSON bruts : l'encodeur de TestClient refuse
        # NaN/Infinity avant l'envoi lorsqu'on utilise son paramètre json=.
        body = (
            '{"name":"non-finite","description":null,'
            '"retention_policy":{},"settings":{"measurement":'
            f"{non_finite}}}"
        )
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            response = client.post(
                "/api/v1/workspaces",
                content=body,
                headers={"content-type": "application/json"},
            )

        assert response.status_code == 422
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["code"] == "request.validation_failed"
    finally:
        store.close()


def test_workspace_metadata_node_limit_accepts_boundary_and_rejects_next_node(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("node-limit-owner")
    store.create_user(owner)
    app = create_app(store)
    app.dependency_overrides[get_current_owner_id] = lambda: owner.id

    try:
        at_limit = _payload("at-node-limit")
        # Un objet racine + 4 095 valeurs = 4 096 nœuds.
        at_limit["settings"] = {f"k{index:x}": True for index in range(4095)}
        over_limit = _payload("over-node-limit")
        over_limit["settings"] = {f"k{index:x}": True for index in range(4096)}

        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            accepted = client.post("/api/v1/workspaces", json=at_limit)
            rejected = client.post("/api/v1/workspaces", json=over_limit)

        assert accepted.status_code == 201
        assert rejected.status_code == 422
        assert rejected.headers["content-type"] == "application/problem+json"
        assert rejected.json()["code"] == "request.validation_failed"
    finally:
        store.close()


def test_request_body_limit_rejects_oversized_content_length_before_reading() -> None:
    async def exercise() -> list[Message]:
        sent: list[Message] = []
        receive_called = False

        async def receive() -> Message:
            nonlocal receive_called
            receive_called = True
            raise AssertionError("Le corps ne doit pas être lu après un Content-Length excessif.")

        async def send(message: Message) -> None:
            sent.append(message)

        async def downstream(scope: Scope, receive: Receive, send: Send) -> None:
            raise AssertionError("La route ne doit pas être appelée.")

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/workspaces",
            "raw_path": b"/api/v1/workspaces",
            "query_string": b"",
            "headers": [(b"host", b"localhost"), (b"content-length", b"4")],
            "server": ("localhost", 8000),
            "client": ("127.0.0.1", 12345),
            "root_path": "",
        }
        await RequestBodyLimitMiddleware(downstream, max_body_bytes=3)(scope, receive, send)
        assert not receive_called
        return sent

    messages = asyncio.run(exercise())
    response_start = next(
        message for message in messages if message["type"] == "http.response.start"
    )
    assert response_start["status"] == 413
    headers = dict(response_start["headers"])
    assert headers[b"content-type"] == b"application/problem+json"
    assert headers[b"cache-control"] == b"no-store"


@pytest.mark.parametrize(
    "bundle_state",
    ["missing_directory", "missing_index", "missing_assets"],
)
def test_api_remains_available_without_a_complete_web_bundle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bundle_state: str,
) -> None:
    static_root = tmp_path / "web"
    if bundle_state == "missing_index":
        (static_root / "assets").mkdir(parents=True)
    elif bundle_state == "missing_assets":
        static_root.mkdir()
        (static_root / "index.html").write_text("<html></html>", encoding="utf-8")

    store = _create_store(tmp_path, monkeypatch)
    app = create_app(store, web_root=static_root)
    assert app.state.web_available is False

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            health = client.get("/health")
            openapi = client.get("/openapi.json")
            web_index = client.get("/")
            web_asset = client.get("/assets/favicon.svg")

        assert health.status_code == 200
        assert health.json() == {"status": "ok"}
        assert openapi.status_code == 200
        assert web_index.status_code == 404
        assert web_asset.status_code == 404
    finally:
        store.close()


def test_session_deadline_headers_are_recomputed_after_route_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = _create_store(tmp_path, monkeypatch)
    owner = _user("session-deadline-owner")
    store.create_user(owner)
    launch_token = secrets.token_urlsafe(32)
    app = create_app(
        store,
        launch_token=launch_token,
        local_owner_id=owner.id,
        session_idle_timeout_seconds=30,
        session_absolute_timeout_seconds=90,
    )
    manager = app.state.local_session_manager
    monotonic_time = 0.0
    manager._clock = lambda: monotonic_time
    session_token = manager.exchange(launch_token)
    assert session_token is not None

    @app.get("/api/v1/__test__/advance-session-clock")
    def advance_session_clock(
        owner_id: Annotated[UUID, Depends(get_current_owner_id)],
    ) -> dict[str, bool]:
        nonlocal monotonic_time
        assert owner_id == owner.id
        monotonic_time += 10.0
        return {"advanced": True}

    try:
        with TestClient(app, base_url="http://127.0.0.1:8000") as client:
            client.cookies.set(
                "sensoriq_launch",
                session_token,
                domain="127.0.0.1",
                path="/api/v1",
            )
            response = client.get("/api/v1/__test__/advance-session-clock")
            received_at_ms = time.time_ns() // 1_000_000

        assert response.status_code == 200
        idle_expires_at = int(response.headers["x-sensoriq-session-idle-expires-at"])
        absolute_expires_at = int(response.headers["x-sensoriq-session-absolute-expires-at"])
        assert 19_000 <= idle_expires_at - received_at_ms <= 20_000
        assert 79_000 <= absolute_expires_at - received_at_ms <= 80_000
        assert "x-sensoriq-session-idle-expires-in" not in response.headers
        assert "x-sensoriq-session-absolute-expires-in" not in response.headers
    finally:
        store.close()
