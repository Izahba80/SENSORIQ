"""Failure-path tests for SQLite governor configuration initialization."""

import sqlite3
from pathlib import Path

import pytest

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


@pytest.mark.parametrize("failure_point", ["insert", "commit"])
def test_configuration_initialization_rolls_back_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_point: str,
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

        def execute(
            self, statement: str, parameters: tuple[object, ...] = ()
        ) -> sqlite3.Cursor:
            normalized = statement.strip().upper()
            is_configuration_insert = normalized.startswith(
                "INSERT INTO RESOURCE_GOVERNOR_CONFIG"
            )
            if failure_point == "insert" and is_configuration_insert:
                raise sqlite3.OperationalError("injected configuration insert failure")
            if (
                failure_point == "commit"
                and normalized == "COMMIT"
                and self.configuration_inserted
            ):
                raise sqlite3.OperationalError("injected configuration commit failure")
            cursor = self.connection.execute(statement, parameters)
            if is_configuration_insert:
                self.configuration_inserted = True
            return cursor

        def close(self) -> None:
            self.connection.close()
            self.closed = True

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
    with pytest.raises(sqlite3.OperationalError, match=expected_message):
        SQLiteResourceGovernor(database, 10_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("initialization connection was not closed after configuration failure")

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
