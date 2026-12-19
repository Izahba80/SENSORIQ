# ruff: noqa: S101, I001

"""Failure-path tests for SQLite owner reservation cleanup."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_release_owner_preserves_reservations_when_delete_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "owner-delete-failure.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    governor.acquire(1_000, owner_id="worker-delete")
    governor.acquire(2_000, owner_id="worker-delete")
    governor.acquire(500, owner_id="worker-other")

    setup = sqlite3.connect(database)
    try:
        setup.execute(
            """
            CREATE TRIGGER fail_owner_reservation_delete
            BEFORE DELETE ON resource_reservation
            WHEN OLD.owner_id = 'worker-delete'
            BEGIN
                SELECT RAISE(ABORT, 'injected DELETE failure');
            END
            """
        )
        setup.commit()
    finally:
        setup.close()

    original_connect = governor._connect
    connections: list[Any] = []

    class TrackingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.closed = True
            self.connection.close()

    def connect(*, timeout: float) -> TrackingConnection:
        connection = TrackingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.IntegrityError, match="injected DELETE failure"):
        governor.release_owner("worker-delete")

    assert len(connections) == 1
    assert connections[0].closed is True
    assert governor.snapshot()["reserved_bytes"] == 3_500

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT owner_id, estimated_bytes FROM resource_reservation "
            "ORDER BY owner_id, estimated_bytes"
        ).fetchall()
    finally:
        verification.close()

    assert rows == [
        ("worker-delete", 1_000),
        ("worker-delete", 2_000),
        ("worker-other", 500),
    ]


def test_release_owner_is_idempotent_when_close_fails_after_delete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "owner-close-failure.db", 10_000)
    governor.acquire(1_000, owner_id="worker-close")
    original_connect = governor._connect
    failure_injected = False
    release_connections: list[Any] = []

    class CloseFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.delete_executed = False
            self.closed = False

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            cursor = self.connection.execute(statement, parameters)
            if statement.lstrip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                self.delete_executed = True
            return cursor

        def close(self) -> None:
            nonlocal failure_injected
            self.closed = True
            self.connection.close()
            if self.delete_executed and not failure_injected:
                failure_injected = True
                raise RuntimeError("injected owner cleanup close failure")

    def connect(*, timeout: float) -> CloseFailingConnection:
        connection = CloseFailingConnection(original_connect(timeout=timeout))
        release_connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(RuntimeError, match="injected owner cleanup close failure"):
        governor.release_owner("worker-close")

    assert failure_injected is True
    assert len(release_connections) == 1
    assert release_connections[0].closed is True
    assert governor.snapshot()["reserved_bytes"] == 0

    assert governor.release_owner("worker-close") == 0
    assert len(release_connections) == 3
    assert all(connection.closed for connection in release_connections)
    assert governor.snapshot()["reserved_bytes"] == 0
