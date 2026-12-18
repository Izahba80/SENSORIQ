"""Snapshot failure handling tests for the SQLite resource governor."""

import sqlite3

import pytest
from benchmarks.s2_executions import resource_governor


def test_snapshot_preserves_query_error_when_connection_close_also_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingConnection:
        closed = False

        def execute(self, _statement: str) -> None:
            raise sqlite3.OperationalError("injected snapshot query failure")

        def close(self) -> None:
            self.closed = True
            raise RuntimeError("injected snapshot connection close failure")

    connection = FailingConnection()
    governor = resource_governor.SQLiteResourceGovernor.__new__(
        resource_governor.SQLiteResourceGovernor
    )
    governor.available_memory_bytes = 10_000
    governor.budget_bytes = 6_000
    governor.max_heavy = 2
    monkeypatch.setattr(governor, "_connect", lambda *, timeout: connection)

    with pytest.raises(
        sqlite3.OperationalError, match="injected snapshot query failure"
    ) as captured:
        governor.snapshot()

    if not connection.closed:
        pytest.fail("snapshot connection remained open after query failure")
    if not any(
        "injected snapshot connection close failure" in note
        for note in getattr(captured.value, "__notes__", [])
    ):
        pytest.fail("connection close failure masked or was not attached to query error")
