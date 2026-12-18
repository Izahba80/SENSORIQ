"""Failure-path tests for SQLite lease release cleanup."""

import sqlite3

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_release_can_be_retried_when_connection_close_fails_after_delete(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "release-close-failure.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    lease = governor.acquire(1_000, owner_id="worker-close")
    original_connect = governor._connect
    failure_injected = False

    class CloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection, timeout: float) -> None:
            self.connection = connection
            self.timeout = timeout
            self.close_calls = 0

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            nonlocal failure_injected
            self.close_calls += 1
            self.connection.close()
            if self.timeout == governor.poll_interval and not failure_injected:
                failure_injected = True
                raise RuntimeError("injected connection close failure")

    connections: list[CloseFailingConnection] = []

    def connect(*, timeout: float) -> CloseFailingConnection:
        connection = CloseFailingConnection(original_connect(timeout=timeout), timeout)
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(RuntimeError, match="injected connection close failure"):
        lease.release()

    if lease._released:
        pytest.fail("lease was marked released despite the close failure")
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("successful DELETE left a reservation behind")

    release_connections = [
        connection for connection in connections if connection.timeout == governor.poll_interval
    ]
    if len(release_connections) != 1 or release_connections[0].close_calls != 1:
        pytest.fail("expected exactly one failed release connection close")

    lease.release()

    if not lease._released:
        pytest.fail("retry did not mark the lease as released")
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("retry left a reservation behind")

    release_connections = [
        connection for connection in connections if connection.timeout == governor.poll_interval
    ]
    if len(release_connections) != 2 or any(
        connection.close_calls != 1 for connection in release_connections
    ):
        pytest.fail("retry did not close a fresh release connection")



def test_release_preserves_delete_error_when_connection_close_also_fails(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "release-delete-and-close-failure.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    lease = governor.acquire(1_000, owner_id="worker-delete-close")
    original_connect = governor._connect

    class DeleteAndCloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.strip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                raise sqlite3.IntegrityError("injected release delete failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            self.closed = True
            raise sqlite3.OperationalError("injected release connection close failure")

    connections: list[DeleteAndCloseFailingConnection] = []

    def connect(*, timeout: float) -> DeleteAndCloseFailingConnection:
        connection = DeleteAndCloseFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(
        sqlite3.IntegrityError, match="injected release delete failure"
    ) as captured:
        lease.release()

    if len(connections) != 1 or not connections[0].closed:
        pytest.fail("release connection was not closed")

    if not any(
        "injected release connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure was not attached to the original DELETE error")

    if lease._released:
        pytest.fail("lease was marked released after the DELETE failed")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    expected = [(lease._lease_id, 1_000, 0, "worker-delete-close")]
    if rows != expected:
        pytest.fail(f"failed release changed the reservation unexpectedly: {rows!r}")
