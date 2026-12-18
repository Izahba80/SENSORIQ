"""Connection lifecycle tests for the SQLite resource governor."""

import sqlite3

import pytest
from benchmarks.s2_executions import resource_governor


def test_connect_closes_connection_when_busy_timeout_setup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingConnection:
        closed = False

        def execute(self, _statement: str) -> None:
            raise sqlite3.OperationalError("busy_timeout setup failed")

        def close(self) -> None:
            self.closed = True

    connection = FailingConnection()
    monkeypatch.setattr(
        resource_governor.sqlite3,
        "connect",
        lambda *args, **kwargs: connection,
    )
    governor = resource_governor.SQLiteResourceGovernor.__new__(
        resource_governor.SQLiteResourceGovernor
    )
    governor.database_path = "unused.sqlite"

    with pytest.raises(sqlite3.OperationalError, match="busy_timeout setup failed"):
        governor._connect(timeout=1.0)

    if not connection.closed:
        pytest.fail("connection remained open after busy_timeout setup failed")


def test_connect_preserves_busy_timeout_error_when_connection_close_also_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingConnection:
        closed = False

        def execute(self, _statement: str) -> None:
            raise sqlite3.OperationalError("busy_timeout setup failed")

        def close(self) -> None:
            self.closed = True
            raise RuntimeError("injected connection close failure")

    connection = FailingConnection()
    monkeypatch.setattr(
        resource_governor.sqlite3,
        "connect",
        lambda *args, **kwargs: connection,
    )
    governor = resource_governor.SQLiteResourceGovernor.__new__(
        resource_governor.SQLiteResourceGovernor
    )
    governor.database_path = "unused.sqlite"

    with pytest.raises(
        sqlite3.OperationalError, match="busy_timeout setup failed"
    ) as captured:
        governor._connect(timeout=1.0)

    if not connection.closed:
        pytest.fail("connection remained open after busy_timeout setup failed")
    if not any(
        "injected connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure masked or was not attached to setup error")

