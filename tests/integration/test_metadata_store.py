"""Vérification des migrations et de l'adaptateur sur les moteurs supportés."""

from __future__ import annotations

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from time import monotonic
from typing import cast
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, Text, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import DBAPIError, IntegrityError

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore, make_engine
from sensoriq.application.identifiers import new_id
from sensoriq.application.metadata_store import (
    MetadataStoreUnavailableError,
    WorkspaceNameConflictError,
    WorkspaceOwnerNotFoundError,
)
from sensoriq.domain.audit_event import AuditEvent
from sensoriq.domain.user import User
from sensoriq.domain.workspace import Workspace

pytestmark = pytest.mark.integration
ALEMBIC_CONFIG = Path(__file__).resolve().parents[2] / "alembic.ini"
FIXED_TIME = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _database_url(path: Path) -> str:
    return URL.create("sqlite", database=str(path)).render_as_string(hide_password=False)


def _migrate(monkeypatch: pytest.MonkeyPatch, url: str, revision: str) -> None:
    monkeypatch.setenv("SENSORIQ_DATABASE_URL", url)
    config = Config(str(ALEMBIC_CONFIG))
    if revision == "base":
        command.downgrade(config, revision)
    else:
        command.upgrade(config, revision)


def _make_user(username: str) -> User:
    return User(
        id=new_id(),
        username=username,
        password_hash=None,
        state="active",
        locale="fr",
        created_at=FIXED_TIME,
        updated_at=FIXED_TIME,
    )


def _make_workspace(owner_id: UUID, name: str) -> Workspace:
    return Workspace(
        id=new_id(),
        owner_id=owner_id,
        name=name,
        description=None,
        state="active",
        retention_policy={"source": "kept"},
        settings={"timezone": "UTC"},
        created_at=FIXED_TIME,
        updated_at=FIXED_TIME,
    )


def _assert_audit_is_append_only(
    engine_url: str,
    event_id: UUID,
) -> None:
    engine = make_engine(engine_url)
    try:
        statements = (
            "UPDATE audit_event SET action = 'changed' WHERE id = :id",
            "DELETE FROM audit_event WHERE id = :id",
        )
        for statement in statements:
            with pytest.raises(DBAPIError), engine.begin() as connection:
                connection.execute(text(statement), {"id": event_id})
    finally:
        engine.dispose()


def test_sqlite_migration_constraints_wal_defaults_and_downgrade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "metadata.db")
    _migrate(monkeypatch, url, "head")

    engine = make_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.scalar(text("PRAGMA foreign_keys")) == 1
            assert connection.scalar(text("PRAGMA journal_mode")) == "wal"
            assert connection.scalar(text("PRAGMA busy_timeout")) == 5000
        inspector = inspect(engine)
        assert {"app_user", "workspace", "audit_event"}.issubset(inspector.get_table_names())
        user_columns = {column["name"]: column for column in inspector.get_columns("app_user")}
        workspace_columns = {
            column["name"]: column for column in inspector.get_columns("workspace")
        }
        assert isinstance(user_columns["id"]["type"], Text)
        assert user_columns["state"]["default"] == "'active'"
        assert user_columns["locale"]["default"] == "'fr'"
        assert isinstance(workspace_columns["retention_policy"]["type"], Text)
        assert isinstance(workspace_columns["settings"]["type"], Text)
        assert inspector.get_indexes("audit_event") == [
            {
                "name": "ix_audit_ws_ts",
                "column_names": ["workspace_id", "ts"],
                "unique": 0,
                "dialect_options": {},
            }
        ]
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO app_user (id, username, created_at, updated_at)
                    VALUES (:id, :username, :created_at, :updated_at)
                    """
                ),
                {
                    "id": str(new_id()),
                    "username": "migration-defaults",
                    "created_at": "2026-12-01 12:00:00",
                    "updated_at": "2026-12-01 12:00:00",
                },
            )
            defaults = connection.execute(
                text("SELECT state, locale FROM app_user WHERE username = :username"),
                {"username": "migration-defaults"},
            ).one()
            assert defaults == ("active", "fr")
    finally:
        engine.dispose()

    _migrate(monkeypatch, url, "base")
    engine = make_engine(url)
    try:
        assert not {"app_user", "workspace", "audit_event"}.intersection(
            inspect(engine).get_table_names()
        )
    finally:
        engine.dispose()


def _make_workspace_created_event(workspace: Workspace) -> AuditEvent:
    return AuditEvent(
        id=new_id(),
        ts=FIXED_TIME,
        actor=f"user:{workspace.owner_id}",
        workspace_id=workspace.id,
        action="workspace.created",
        resource_kind="workspace",
        resource_id=str(workspace.id),
        outcome="success",
        context=None,
    )


def _assert_workspace_creation_audit_is_atomic(
    store: SQLAlchemyMetadataStore,
    owner: User,
) -> None:
    workspace = _make_workspace(owner.id, f"audited-{new_id()}")
    event = _make_workspace_created_event(workspace)
    store.create_workspace_with_audit_event(workspace, event)

    with store._engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                {"id": str(event.id)},
            )
            == 1
        )
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM workspace WHERE id = :id"),
                {"id": str(workspace.id)},
            )
            == 1
        )

    rollback_workspace = _make_workspace(owner.id, f"rollback-{new_id()}")
    duplicate_event = replace(
        event,
        workspace_id=rollback_workspace.id,
        resource_id=str(rollback_workspace.id),
    )
    with pytest.raises(IntegrityError):
        store.create_workspace_with_audit_event(rollback_workspace, duplicate_event)
    assert store.list_workspaces(owner.id) == (workspace,)

    orphan_workspace = _make_workspace(new_id(), f"orphan-{new_id()}")
    orphan_event = _make_workspace_created_event(orphan_workspace)
    with pytest.raises(WorkspaceOwnerNotFoundError):
        store.create_workspace_with_audit_event(orphan_workspace, orphan_event)
    assert store.list_workspaces(owner.id) == (workspace,)
    with store._engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                {"id": str(orphan_event.id)},
            )
            == 0
        )

    conflicting_workspace = _make_workspace(owner.id, workspace.name)
    conflicting_event = _make_workspace_created_event(conflicting_workspace)
    with pytest.raises(WorkspaceNameConflictError):
        store.create_workspace_with_audit_event(conflicting_workspace, conflicting_event)
    with store._engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                {"id": str(conflicting_event.id)},
            )
            == 0
        )

    # Une transaction en échec ne doit pas laisser le store inutilisable :
    # une nouvelle création doit encore persister l'espace et son audit.
    recovered_workspace = _make_workspace(owner.id, f"recovered-{new_id()}")
    recovered_event = _make_workspace_created_event(recovered_workspace)
    store.create_workspace_with_audit_event(recovered_workspace, recovered_event)
    assert {item.id for item in store.list_workspaces(owner.id)} == {
        workspace.id,
        recovered_workspace.id,
    }
    with store._engine.connect() as connection:
        assert (
            connection.scalar(
                text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                {"id": str(recovered_event.id)},
            )
            == 1
        )


def _create_audited_workspace(
    store: SQLAlchemyMetadataStore,
    workspace: Workspace,
) -> None:
    """Crée un espace de test par le même chemin atomique que l'application."""
    store.create_workspace_with_audit_event(
        workspace,
        _make_workspace_created_event(workspace),
    )


def test_sqlite_store_scopes_workspaces_and_audit_is_append_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "metadata.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)

    owner = _make_user("owner")
    offset_time = datetime.fromisoformat("2026-12-01T07:00:00-05:00")
    owner = replace(owner, created_at=offset_time, updated_at=offset_time)
    other_owner = _make_user("other")
    first_workspace = _make_workspace(owner.id, "first")
    other_workspace = _make_workspace(other_owner.id, "private")
    event = AuditEvent(
        id=new_id(),
        ts=FIXED_TIME,
        actor=f"user:{owner.id}",
        workspace_id=first_workspace.id,
        action="workspace.created",
        resource_kind="workspace",
        resource_id=str(first_workspace.id),
        outcome="success",
        context={"source": "test"},
    )

    try:
        store.create_user(owner)
        store.create_user(other_owner)
        assert store.get_user_by_id(owner.id) == replace(
            owner,
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
        )
        assert store.get_user_by_id(new_id()) is None
        assert store.get_user_by_username(owner.username) == replace(
            owner,
            created_at=FIXED_TIME,
            updated_at=FIXED_TIME,
        )
        assert store.get_user_by_username("missing") is None

        _create_audited_workspace(store, first_workspace)
        _create_audited_workspace(store, other_workspace)
        assert store.list_workspaces(owner.id) == (first_workspace,)
        assert store.list_workspaces(other_owner.id) == (other_workspace,)

        store.append_audit_event(event)
    finally:
        store.close()

    _assert_audit_is_append_only(url, event.id)


def test_sqlite_workspace_creation_and_audit_are_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "workspace-audit.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    owner = _make_user("workspace-audit-owner")
    try:
        store.create_user(owner)
        _assert_workspace_creation_audit_is_atomic(store, owner)
    finally:
        store.close()


def test_sqlite_rejects_duplicate_users_workspaces_and_unknown_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "metadata.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    owner = _make_user("owner")
    workspace = _make_workspace(owner.id, "same-name")

    try:
        store.create_user(owner)
        _create_audited_workspace(store, workspace)
        with pytest.raises(IntegrityError):
            store.create_user(_make_user("owner"))
        with pytest.raises(WorkspaceNameConflictError):
            _create_audited_workspace(store, _make_workspace(owner.id, "same-name"))
        with pytest.raises(WorkspaceOwnerNotFoundError):
            _create_audited_workspace(store, _make_workspace(new_id(), "orphan"))
    finally:
        store.close()


def test_sqlite_concurrent_workspace_name_conflict_is_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "concurrent.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    owner = _make_user("concurrent-owner")
    store.create_user(owner)
    workspaces = (
        _make_workspace(owner.id, "same-name"),
        _make_workspace(owner.id, "same-name"),
    )
    barrier = Barrier(len(workspaces))

    def create(workspace: Workspace) -> str:
        barrier.wait(timeout=5)
        try:
            _create_audited_workspace(store, workspace)
        except WorkspaceNameConflictError:
            return "conflict"
        return "created"

    try:
        with ThreadPoolExecutor(max_workers=len(workspaces)) as executor:
            results = list(executor.map(create, workspaces))
        assert sorted(results) == ["conflict", "created"]
        assert len(store.list_workspaces(owner.id)) == 1
        with store._engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT COUNT(*) FROM audit_event WHERE actor = :actor"),
                    {"actor": f"user:{owner.id}"},
                )
                == 1
            )
    finally:
        store.close()


def _safe_postgres_test_url() -> str:
    value = os.environ.get("SENSORIQ_TEST_POSTGRES_URL")
    if value is None:
        pytest.skip("SENSORIQ_TEST_POSTGRES_URL n'est pas configurée.")
    parsed_url = make_url(value)
    if (
        parsed_url.get_backend_name() != "postgresql"
        or parsed_url.database != "sensoriq_test"
        or parsed_url.host not in ("localhost", "127.0.0.1", "::1")
    ):
        pytest.fail(
            "Les tests PostgreSQL exigent localhost et une base dédiée nommée sensoriq_test."
        )
    return value


def test_postgresql_concurrent_workspace_name_conflict_is_atomic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _safe_postgres_test_url()
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    owner = _make_user(f"concurrent-owner-{new_id()}")
    store.create_user(owner)
    workspaces = (
        _make_workspace(owner.id, "same-name"),
        _make_workspace(owner.id, "same-name"),
    )
    barrier = Barrier(len(workspaces))

    def create(workspace: Workspace) -> str:
        barrier.wait(timeout=5)
        try:
            _create_audited_workspace(store, workspace)
        except WorkspaceNameConflictError:
            return "conflict"
        return "created"

    try:
        with ThreadPoolExecutor(max_workers=len(workspaces)) as executor:
            results = list(executor.map(create, workspaces))
        assert sorted(results) == ["conflict", "created"]
        assert len(store.list_workspaces(owner.id)) == 1
        with store._engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT COUNT(*) FROM audit_event WHERE actor = :actor"),
                    {"actor": f"user:{owner.id}"},
                )
                == 1
            )
    finally:
        store.close()


def _assert_concurrent_audit_appends(
    store: SQLAlchemyMetadataStore,
    actor: str,
) -> None:
    events = tuple(
        AuditEvent(
            id=new_id(),
            ts=FIXED_TIME,
            actor=actor,
            workspace_id=None,
            action="concurrency.test",
            resource_kind=None,
            resource_id=str(index),
            outcome="success",
            context={"sequence": index},
        )
        for index in range(8)
    )
    barrier = Barrier(len(events))

    def append(event: AuditEvent) -> None:
        barrier.wait(timeout=5)
        store.append_audit_event(event)

    with ThreadPoolExecutor(max_workers=len(events)) as executor:
        list(executor.map(append, events))

    with store._engine.connect() as connection:
        stored_ids = {
            UUID(str(row[0]))
            for row in connection.execute(
                text("SELECT id FROM audit_event WHERE actor = :actor"),
                {"actor": actor},
            )
        }
    assert stored_ids == {event.id for event in events}


def test_sqlite_concurrent_audit_appends_preserve_all_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "concurrent-audit.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    actor = f"concurrent-audit:{new_id()}"
    try:
        _assert_concurrent_audit_appends(store, actor)
    finally:
        store.close()


def test_postgresql_concurrent_audit_appends_preserve_all_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _safe_postgres_test_url()
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    actor = f"concurrent-audit:{new_id()}"
    try:
        _assert_concurrent_audit_appends(store, actor)
    finally:
        store.close()


def test_postgresql_workspace_creation_and_audit_are_atomic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _safe_postgres_test_url()
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    owner = _make_user(f"workspace-audit-owner-{new_id()}")
    try:
        store.create_user(owner)
        _assert_workspace_creation_audit_is_atomic(store, owner)
    finally:
        store.close()


def test_postgresql_migration_store_jsonb_and_audit_trigger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _safe_postgres_test_url()
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)

    owner = _make_user(f"owner-{new_id()}")
    workspace = _make_workspace(owner.id, "workspace")
    audit_event = AuditEvent(
        id=new_id(),
        ts=FIXED_TIME,
        actor=f"user:{owner.id}",
        workspace_id=workspace.id,
        action="workspace.created",
        resource_kind="workspace",
        resource_id=str(workspace.id),
        outcome="success",
        context={"source": "integration"},
    )
    try:
        store.create_user(owner)
        _create_audited_workspace(store, workspace)
        store.append_audit_event(audit_event)
        assert store.get_user_by_username(owner.username) == owner
        assert store.list_workspaces(owner.id) == (workspace,)
        with pytest.raises(WorkspaceNameConflictError):
            _create_audited_workspace(store, _make_workspace(owner.id, workspace.name))
        with pytest.raises(WorkspaceOwnerNotFoundError):
            _create_audited_workspace(store, _make_workspace(new_id(), "orphan"))

        inspector = inspect(store._engine)
        workspace_columns = {
            column["name"]: column["type"] for column in inspector.get_columns("workspace")
        }
        assert isinstance(workspace_columns["settings"], JSONB)
        assert isinstance(workspace_columns["id"], PGUUID)
        assert cast(DateTime, workspace_columns["created_at"]).timezone is True
    finally:
        store.close()

    _assert_audit_is_append_only(url, audit_event.id)


def test_sqlite_write_lock_timeout_fails_without_partial_audit_event(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "write-lock-timeout.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    blocker_engine = make_engine(url)
    event = AuditEvent(
        id=new_id(),
        ts=FIXED_TIME,
        actor="sqlite-lock-timeout-test",
        workspace_id=None,
        action="lock.timeout",
        resource_kind=None,
        resource_id=None,
        outcome="error",
        context=None,
    )

    try:
        # Ouvre les connexions avant de prendre le verrou afin que les PRAGMA
        # d'initialisation ne faussent pas la mesure du délai d'attente.
        with store._engine.connect():
            pass
        blocker_connection = blocker_engine.connect()
        try:
            blocker_connection.exec_driver_sql("BEGIN IMMEDIATE")
            started_at = monotonic()
            with pytest.raises(DBAPIError) as exc_info:
                store.append_audit_event(event)
            elapsed = monotonic() - started_at

            assert isinstance(exc_info.value.orig, sqlite3.OperationalError)
            assert "locked" in str(exc_info.value.orig).casefold()
            assert 4.0 <= elapsed < 10.0
        finally:
            blocker_connection.rollback()
            blocker_connection.close()

        with store._engine.connect() as connection:
            stored_count = connection.scalar(
                text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                {"id": str(event.id)},
            )
        assert stored_count == 0
    finally:
        blocker_engine.dispose()
        store.close()


def test_sqlite_workspace_creation_lock_timeout_rolls_back_workspace_and_audit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = _database_url(tmp_path / "workspace-lock-timeout.db")
    _migrate(monkeypatch, url, "head")
    store = SQLAlchemyMetadataStore.from_url(url)
    blocker_engine = make_engine(url)
    owner = _make_user("workspace-lock-owner")
    workspace = _make_workspace(owner.id, "locked-create")
    event = _make_workspace_created_event(workspace)

    try:
        store.create_user(owner)
        with store._engine.connect():
            pass
        blocker_connection = blocker_engine.connect()
        try:
            blocker_connection.exec_driver_sql("BEGIN IMMEDIATE")
            with pytest.raises(MetadataStoreUnavailableError):
                store.create_workspace_with_audit_event(workspace, event)
        finally:
            blocker_connection.rollback()
            blocker_connection.close()

        assert store.list_workspaces(owner.id) == ()
        with store._engine.connect() as connection:
            assert (
                connection.scalar(
                    text("SELECT COUNT(*) FROM workspace WHERE id = :id"),
                    {"id": str(workspace.id)},
                )
                == 0
            )
            assert (
                connection.scalar(
                    text("SELECT COUNT(*) FROM audit_event WHERE id = :id"),
                    {"id": str(event.id)},
                )
                == 0
            )
    finally:
        blocker_engine.dispose()
        store.close()
