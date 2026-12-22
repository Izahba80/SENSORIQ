"""Failure-path tests for SQLite reservation migration."""

import sqlite3
from pathlib import Path

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_migration_preserves_original_error_when_rollback_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "migration-rollback-failure.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT, diagnostic TEXT)"
    )
    setup.execute(
        "INSERT INTO resource_reservation "
        "VALUES ('preserve-me', 1234, 1, 'worker-old', 'keep metadata')"
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    setup.close()

    original_connect = SQLiteResourceGovernor._connect
    connections = []

    class RollbackFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple[object, ...] = ()) -> sqlite3.Cursor:
            if statement.strip().upper() == "ROLLBACK":
                raise sqlite3.OperationalError("injected migration rollback failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    def connect_with_failure(
        governor: SQLiteResourceGovernor, *, busy_timeout_s: float | None = None
    ) -> RollbackFailingConnection:
        connection = RollbackFailingConnection(
            original_connect(governor, busy_timeout_s=busy_timeout_s)
        )
        connections.append(connection)
        return connection

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect_with_failure)

    with pytest.raises(RuntimeError, match="schéma de colonnes non pris en charge") as captured:
        SQLiteResourceGovernor(database, 10_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("migration connection was not closed after rollback failure")
    if not any(
        "injected migration rollback failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("rollback failure was not attached to the original migration error")

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    if after_schema != before_schema:
        pytest.fail("migration changed the legacy schema after rollback failure")
    if rows != [("preserve-me", 1234, 1, "worker-old", "keep metadata")]:
        pytest.fail(f"migration changed legacy reservation data: {rows!r}")


def test_owner_column_migration_preserves_original_error_when_rollback_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "owner-column-rollback-failure.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)))"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('preserve-me', 1234, 1)")
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    setup.close()

    original_connect = SQLiteResourceGovernor._connect
    connections = []

    class FaultInjectingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def set_authorizer(self, callback: object) -> None:
            self.connection.set_authorizer(callback)  # type: ignore[arg-type]

        def execute(self, statement: str, parameters: tuple[object, ...] = ()) -> sqlite3.Cursor:
            normalized = " ".join(statement.split()).upper()
            if normalized.startswith("ALTER TABLE RESOURCE_RESERVATION ADD COLUMN OWNER_ID"):
                raise sqlite3.OperationalError("injected owner column migration failure")
            if normalized == "ROLLBACK":
                raise sqlite3.OperationalError("injected owner column rollback failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    def connect_with_failure(
        governor: SQLiteResourceGovernor, *, busy_timeout_s: float | None = None
    ) -> FaultInjectingConnection:
        connection = FaultInjectingConnection(
            original_connect(governor, busy_timeout_s=busy_timeout_s)
        )
        connections.append(connection)
        return connection

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect_with_failure)

    with pytest.raises(
        sqlite3.OperationalError, match="injected owner column migration failure"
    ) as captured:
        SQLiteResourceGovernor(database, 10_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("initialization connection was not closed after owner column migration failure")
    if not any(
        "injected owner column rollback failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail(
            "rollback failure was not attached to the original owner column migration error"
        )

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        columns = {
            row[1] for row in verification.execute("PRAGMA table_info(resource_reservation)")
        }
        rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    if after_schema != before_schema:
        pytest.fail("owner column migration changed the schema after rollback failure")
    if "owner_id" in columns:
        pytest.fail("owner_id column remained after failed migration")
    if rows != [("preserve-me", 1234, 1)]:
        pytest.fail(f"owner column migration changed reservation data: {rows!r}")


def test_migration_can_be_retried_after_transient_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "migration-retry-after-failure.db"
    original_migration = SQLiteResourceGovernor._migrate_reservations_locked
    failed_once = False

    def fail_first_migration(connection: sqlite3.Connection) -> None:
        nonlocal failed_once
        if not failed_once:
            failed_once = True
            raise RuntimeError("transient migration failure")
        original_migration(connection)

    monkeypatch.setattr(
        SQLiteResourceGovernor,
        "_migrate_reservations_locked",
        staticmethod(fail_first_migration),
    )
    with pytest.raises(RuntimeError, match="transient migration failure"):
        SQLiteResourceGovernor(database, 10_000)

    monkeypatch.setattr(
        SQLiteResourceGovernor,
        "_migrate_reservations_locked",
        staticmethod(original_migration),
    )
    governor = SQLiteResourceGovernor(database, 10_000)
    assert governor.snapshot()["reserved_bytes"] == 0  # noqa: S101
    verification = sqlite3.connect(database)
    try:
        columns = [
            row[1] for row in verification.execute("PRAGMA table_info(resource_reservation)")
        ]
    finally:
        verification.close()
    assert columns == ["lease_id", "estimated_bytes", "heavy", "owner_id"]  # noqa: S101
