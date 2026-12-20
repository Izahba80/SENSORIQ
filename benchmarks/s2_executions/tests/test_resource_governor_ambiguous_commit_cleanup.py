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
                raise sqlite3.OperationalError("database is locked after successful COMMIT")
            return cursor

        def close(self) -> None:
            self.connection.close()

    class CleanupFailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection
            self.delete_error: sqlite3.OperationalError | None = None

        def execute(self, statement: str, parameters: tuple = ()) -> sqlite3.Cursor:
            if statement.strip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                self.delete_error = sqlite3.OperationalError("injected cleanup failure")
                raise self.delete_error
            return self.connection.execute(statement, parameters)

        def close(self) -> None:
            self.connection.close()
            raise RuntimeError("injected cleanup connection close failure")

    cleanup_connections: list[CleanupFailingConnection] = []
    connect_calls = 0

    def connect(*, timeout: float):
        nonlocal connect_calls
        connect_calls += 1
        connection = original_connect(timeout=timeout)
        if connect_calls == 1:
            return CommitThenLockingConnection(connection)
        if connect_calls == 2:
            cleanup_connection = CleanupFailingConnection(connection)
            cleanup_connections.append(cleanup_connection)
            return cleanup_connection
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(
        sqlite3.OperationalError, match="database is locked after successful COMMIT"
    ) as captured:
        governor.acquire(1_000, timeout=0)

    if connect_calls != 2:
        pytest.fail(f"expected admission and cleanup connections, got {connect_calls}")
    if not any(
        "injected cleanup failure" in note for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("cleanup failure was not attached to the original COMMIT error")
    cleanup_error = cleanup_connections[0].delete_error
    if cleanup_error is None or not any(
        "injected cleanup connection close failure" in note
        for note in getattr(cleanup_error, "__notes__", [])
    ):
        pytest.fail("cleanup connection close failure masked or was not attached to DELETE error")

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT estimated_bytes, heavy FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()

    if rows != [(1_000, 0)]:
        pytest.fail(f"expected the uncleaned committed reservation, got {rows!r}")

    # owner_id implicite est récupérable même lorsque acquire() a échoué.
    monkeypatch.setattr(governor, "_connect", original_connect)
    if governor.release_owner(governor.owner_id) != 1:
        pytest.fail("implicit owner recovery did not remove the orphan reservation")
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("orphan reservation remained after owner recovery")
