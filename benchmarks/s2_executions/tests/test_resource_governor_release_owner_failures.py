"""Failure-path tests for SQLite owner reservation cleanup."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_release_owner_preserves_reservations_when_delete_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "owner-delete-failure.db", 10_000)
    governor.acquire(1_000, owner_id="worker-delete")
    original_connect = governor._connect
    connections: list[Any] = []

    class DeleteFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.closed = False

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.lstrip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                raise sqlite3.OperationalError("injected DELETE failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.closed = True
            self.connection.close()

    def connect(*, timeout: float) -> DeleteFailingConnection:
        connection = DeleteFailingConnection(original_connect(timeout=timeout))
        connections.append(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="injected DELETE failure"):
        governor.release_owner("worker-delete")

    assert len(connections) == 1
    assert connections[0].closed is True
    assert governor.snapshot()["reserved_bytes"] == 1_000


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

# ruff: noqa: S101, I001  (assert idiomatique ; import du banc isolé)
