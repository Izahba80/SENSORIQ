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

    with pytest.raises(sqlite3.OperationalError, match="busy_timeout setup failed") as captured:
        governor._connect(timeout=1.0)

    if not connection.closed:
        pytest.fail("connection remained open after busy_timeout setup failed")
    if not any(
        "injected connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure masked or was not attached to setup error")



def test_initialization_reports_close_failure_after_committed_configuration(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "successful-init-close-failure.db"
    original_connect = resource_governor.SQLiteResourceGovernor._connect

    class CloseFailsAfterInitialization:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self.connection = connection

        def close(self) -> None:
            self.connection.close()
            raise sqlite3.OperationalError("post-initialization close failed")

        def __getattr__(self, name: str):
            return getattr(self.connection, name)

    def connect(governor, *, timeout: float):
        return CloseFailsAfterInitialization(original_connect(governor, timeout=timeout))

    monkeypatch.setattr(resource_governor.SQLiteResourceGovernor, "_connect", connect)

    with pytest.raises(RuntimeError, match="initialisation SQLite validée"):
        resource_governor.SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        config = verification.execute(
            "SELECT available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config WHERE singleton = 1"
        ).fetchone()
    finally:
        verification.close()
    assert config == (10_000, 6_000, 2)  # noqa: S101
