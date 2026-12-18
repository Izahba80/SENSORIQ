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

    class CloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.close_calls = 0

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.close_calls += 1
            self.connection.close()
            if self.close_calls == 1:
                raise RuntimeError("injected connection close failure")

    connections: list[CloseFailingConnection] = []

    def connect(*, timeout: float) -> CloseFailingConnection:
        connection = CloseFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(RuntimeError, match="injected connection close failure"):
        lease.release()

    if lease._released:
        pytest.fail("lease was marked released despite the close failure")
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("successful DELETE left a reservation behind")
    if len(connections) != 1 or connections[0].close_calls != 1:
        pytest.fail("expected exactly one connection close attempt")

    lease.release()

    if not lease._released:
        pytest.fail("retry did not mark the lease as released")
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("retry left a reservation behind")
    if connections[0].close_calls != 2:
        pytest.fail("retry did not close its connection")
