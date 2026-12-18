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

    original_connect = sqlite3.connect
    start_together = threading.Barrier(2)

    successes: list[SQLiteResourceGovernor] = []
    failures: list[BaseException] = []

    def initialize() -> None:
        try:
            start_together.wait(timeout=5)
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
        columns = [row[1] for row in verify.execute("PRAGMA table_info(resource_reservation)")]
    finally:
        verify.close()

    assert columns == ["lease_id", "estimated_bytes", "heavy", "owner_id"]  # noqa: S101
