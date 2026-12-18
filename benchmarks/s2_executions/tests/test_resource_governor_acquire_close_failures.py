"""Failure-path tests for SQLite admission connection close errors."""

import sqlite3

import pytest

from benchmarks.s2_executions import resource_governor


def test_acquire_preserves_admission_error_when_connection_close_also_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "acquire-insert-and-close-failure.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class InsertAndCloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.strip().upper().startswith("INSERT INTO RESOURCE_RESERVATION"):
                raise sqlite3.IntegrityError("injected admission insert failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True
            raise sqlite3.OperationalError("injected connection close failure")

    connections: list[InsertAndCloseFailingConnection] = []

    def connect(*, timeout: float) -> InsertAndCloseFailingConnection:
        connection = InsertAndCloseFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(
        sqlite3.IntegrityError, match="injected admission insert failure"
    ) as captured:
        governor.acquire(1_000)

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("admission connection was not closed")

    if not any(
        "injected connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure was not attached to the original error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows:
        pytest.fail(f"failed admission left reservation rows: {rows!r}")
