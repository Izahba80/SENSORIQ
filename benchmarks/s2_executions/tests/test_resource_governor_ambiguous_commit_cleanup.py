"""Regression tests for ambiguous SQLite COMMIT cleanup failures."""

import sqlite3

import pytest

from benchmarks.s2_executions import resource_governor


def test_ambiguous_locked_commit_surfaces_cleanup_failure_instead_of_retrying(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "ambiguous-locked-commit.db"
    governor = resource_governor.SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class CommitThenLockingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection

        @property
        def in_transaction(self) -> bool:
            return self.connection.in_transaction

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            cursor = self.connection.execute(statement, parameters)
            if statement.strip().upper() == "COMMIT":
                raise sqlite3.OperationalError(
                    "database is locked after successful COMMIT"
                )
            return cursor

        def close(self) -> None:
            self.connection.close()

    class CleanupFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.strip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                raise sqlite3.OperationalError("injected cleanup failure")
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()

    connect_calls = 0

    def connect(*, timeout: float):
        nonlocal connect_calls
        connect_calls += 1
        connection = original_connect(timeout=timeout)
        if connect_calls == 1:
            return CommitThenLockingConnection(connection)
        if connect_calls == 2:
            return CleanupFailingConnection(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(
        sqlite3.OperationalError, match="database is locked after successful COMMIT"
    ) as captured:
        governor.acquire(1_000, timeout=0)

    assert connect_calls == 2
    assert any(
        "injected cleanup failure" in note
        for note in getattr(captured.value, "__notes__", [])
    )

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    assert rows == [(1_000, 0)]
