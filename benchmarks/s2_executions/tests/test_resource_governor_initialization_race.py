"""Regression tests for concurrent SQLite governor initialization."""

import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_concurrent_initialization_adds_owner_id_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = tmp_path / "concurrent-initialization.db"
    setup = sqlite3.connect(database)
    setup.execute(
        """
        CREATE TABLE resource_reservation (
            lease_id TEXT PRIMARY KEY,
            estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
            heavy INTEGER NOT NULL CHECK (heavy IN (0, 1))
        )
        """
    )
    setup.commit()
    setup.close()

    both_checked_columns = threading.Barrier(2)
    original_connect = sqlite3.connect

    class SynchronizedConnection(sqlite3.Connection):
        def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
            if sql.strip().upper() == "PRAGMA TABLE_INFO(RESOURCE_RESERVATION)":
                both_checked_columns.wait(timeout=5)
            return super().execute(sql, parameters)

    def synchronized_connect(*args, **kwargs):
        kwargs["factory"] = SynchronizedConnection
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", synchronized_connect)

    successes: list[SQLiteResourceGovernor] = []
    failures: list[BaseException] = []

    def initialize() -> None:
        try:
            successes.append(SQLiteResourceGovernor(database, 10_000))
        except BaseException as error:
            failures.append(error)

    threads = [threading.Thread(target=initialize) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert all(not thread.is_alive() for thread in threads)  # noqa: S101
    assert failures == []  # noqa: S101
    assert len(successes) == 2  # noqa: S101

    verify = original_connect(database)
    try:
        columns = [
            row[1] for row in verify.execute("PRAGMA table_info(resource_reservation)")
        ]
    finally:
        verify.close()

    assert columns == ["lease_id", "estimated_bytes", "heavy", "owner_id"]  # noqa: S101
