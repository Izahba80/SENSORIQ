"""Failure-path tests for SQLite governor configuration initialization."""

import sqlite3
from pathlib import Path

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


@pytest.mark.parametrize("failure_point", ["insert", "commit"])
@pytest.mark.parametrize("close_fails", [False, True])
def test_configuration_initialization_rolls_back_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
    close_fails: bool,
) -> None:
    database = tmp_path / f"configuration-{failure_point}-failure.db"
    original_connect = SQLiteResourceGovernor._connect
    connections = []

    class FaultInjectingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False
            self.configuration_inserted = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple[object, ...] = ()) -> sqlite3.Cursor:
            normalized = statement.strip().upper()
            is_configuration_insert = normalized.startswith("INSERT INTO RESOURCE_GOVERNOR_CONFIG")
            if failure_point == "insert" and is_configuration_insert:
                raise sqlite3.OperationalError("injected configuration insert failure")
            if failure_point == "commit" and normalized == "COMMIT" and self.configuration_inserted:
                raise sqlite3.OperationalError("injected configuration commit failure")
            cursor = self.connection.execute(statement, parameters)
            if is_configuration_insert:
                self.configuration_inserted = True
            return cursor

        def close(self) -> None:
            self.connection.close()
            self.closed = True
            if close_fails:
                raise sqlite3.OperationalError("injected connection close failure")

    def connect_with_failure(
        governor: SQLiteResourceGovernor, *, timeout: float
    ) -> FaultInjectingConnection:
        connection = FaultInjectingConnection(original_connect(governor, timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect_with_failure)

    expected_message = (
        "configuration insert failure"
        if failure_point == "insert"
        else "configuration commit failure"
    )
    with pytest.raises(sqlite3.OperationalError, match=expected_message) as captured:
        SQLiteResourceGovernor(database, 10_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("initialization connection was not closed after configuration failure")
    if close_fails and not any(
        "injected connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure was not attached to the initialization error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"partial configuration remained after rollback: {rows!r}")


def test_configuration_mismatch_preserves_error_when_rollback_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "configuration-mismatch-rollback-failure.db"
    SQLiteResourceGovernor(database, 10_000)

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
                raise sqlite3.OperationalError("injected configuration rollback failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True

    def connect_with_failure(
        governor: SQLiteResourceGovernor, *, timeout: float
    ) -> RollbackFailingConnection:
        connection = RollbackFailingConnection(original_connect(governor, timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect_with_failure)

    with pytest.raises(ValueError, match="configuration") as captured:
        SQLiteResourceGovernor(database, 20_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("configuration connection was not closed after rollback failure")
    if not any(
        "injected configuration rollback failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("rollback failure was not attached to the configuration error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config"
        ).fetchall()
    finally:
        verification.close()

    if rows != [(1, 10_000, 6_000, 2)]:
        pytest.fail(f"configuration changed after rejected initialization: {rows!r}")


def test_configuration_initialization_rejects_duplicate_singleton_rows(
    tmp_path: Path,
) -> None:
    database = tmp_path / "configuration-duplicate-singleton.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_governor_config ("
        "singleton INTEGER, "
        "available_memory_bytes INTEGER NOT NULL, "
        "budget_bytes INTEGER NOT NULL, "
        "max_heavy INTEGER NOT NULL)"
    )
    setup.executemany(
        "INSERT INTO resource_governor_config VALUES (?, ?, ?, ?)",
        [(1, 10_000, 6_000, 2), (1, 20_000, 12_000, 4)],
    )
    setup.commit()
    before_rows = setup.execute(
        "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
        "FROM resource_governor_config ORDER BY rowid"
    ).fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="plusieurs lignes singleton"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_rows = verification.execute(
            "SELECT singleton, available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config ORDER BY rowid"
        ).fetchall()
    finally:
        verification.close()

    if after_rows != before_rows:
        pytest.fail(f"duplicate configuration rows were modified: {after_rows!r}")



def test_configuration_initialization_can_be_retried_after_transient_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "configuration-retry-after-failure.db"
    original_connect = SQLiteResourceGovernor._connect
    failed_once = False

    class FailFirstConfigurationInsert:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection

        def execute(self, statement: str, parameters: tuple = ()):
            nonlocal failed_once
            if (
                not failed_once
                and statement.strip().upper().startswith("INSERT INTO RESOURCE_GOVERNOR_CONFIG")
            ):
                failed_once = True
                raise sqlite3.OperationalError("transient configuration insert failure")
            return self.connection.execute(statement, parameters)

        def __getattr__(self, name: str):
            return getattr(self.connection, name)

    def connect(governor, *, timeout: float):
        return FailFirstConfigurationInsert(original_connect(governor, timeout=timeout))

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect)
    with pytest.raises(sqlite3.OperationalError, match="transient configuration insert failure"):
        SQLiteResourceGovernor(database, 10_000)

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", original_connect)
    governor = SQLiteResourceGovernor(database, 10_000)
    assert governor.snapshot()["reserved_bytes"] == 0  # noqa: S101
