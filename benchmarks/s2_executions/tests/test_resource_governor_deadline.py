"""Tests du délai global d'admission SQLite."""

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


@pytest.mark.parametrize("slow_operation", ["capacity_query", "insert", "commit"])
def test_sqlite_admission_timeout_includes_slow_sql_operations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, slow_operation: str
) -> None:
    database = tmp_path / f"slow-{slow_operation}.db"
    governor = SQLiteResourceGovernor(database, 10_000, poll_interval=0.01)
    original_connect = governor._connect

    class SlowQueryConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            is_slow_operation = (
                (
                    slow_operation == "capacity_query"
                    and statement.startswith("SELECT COALESCE(SUM(estimated_bytes)")
                )
                or (
                    slow_operation == "insert"
                    and statement.startswith("INSERT INTO resource_reservation")
                )
                or (slow_operation == "commit" and statement == "COMMIT")
            )
            if is_slow_operation:
                time.sleep(0.05)
            return self._connection.execute(statement, parameters)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> SlowQueryConnection:
        return SlowQueryConnection(original_connect(timeout=timeout))

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(TimeoutError, match="délai global"):
        governor.acquire(1_000, timeout=0.01)

    monkeypatch.setattr(governor, "_connect", original_connect)
    if governor.snapshot()["reserved_bytes"] != 0:
        pytest.fail("Une réservation subsiste après le timeout d'admission.")
