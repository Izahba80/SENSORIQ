"""Regression test for simultaneous owner DELETE and connection-close failures."""

import sqlite3

import pytest

from benchmarks.s2_executions import resource_governor


def test_release_owner_preserves_delete_error_when_connection_close_also_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "owner-delete-and-close-failure.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    governor.acquire(1_000, owner_id="worker-delete-close")
    original_connect = governor._connect

    class DeleteAndCloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.strip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                raise sqlite3.IntegrityError("injected owner DELETE failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True
            raise sqlite3.OperationalError("injected owner connection close failure")

    connections: list[DeleteAndCloseFailingConnection] = []

    def connect(*, timeout: float) -> DeleteAndCloseFailingConnection:
        connection = DeleteAndCloseFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(
        sqlite3.IntegrityError, match="injected owner DELETE failure"
    ) as captured:
        governor.release_owner("worker-delete-close")

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("owner cleanup connection was not closed")
    if not any(
        "injected owner connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure masked or was not attached to DELETE error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT owner_id, estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows != [("worker-delete-close", 1_000, 0)]:
        pytest.fail(f"failed owner cleanup changed reservations unexpectedly: {rows!r}")
