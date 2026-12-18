"""Atomicity tests for each SQLite reservation-table reconstruction step."""

import sqlite3
from pathlib import Path

import pytest

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


@pytest.mark.parametrize(
    "failure_prefix",
    [
        "CREATE TABLE RESOURCE_RESERVATION_V2",
        "INSERT INTO RESOURCE_RESERVATION_V2",
        "DROP TABLE RESOURCE_RESERVATION",
        "ALTER TABLE RESOURCE_RESERVATION_V2 RENAME TO RESOURCE_RESERVATION",
    ],
    ids=["create-temporary-table", "copy-reservations", "drop-legacy-table", "rename-table"],
)
def test_migration_reconstruction_failure_rolls_back_without_data_loss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_prefix: str,
) -> None:
    database = tmp_path / "migration-reconstruction-atomicity.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    expected_rows = [
        ("keep-first", 1234, 1, "worker-a"),
        ("keep-second", 5678, 0, "worker-b"),
    ]
    setup.executemany("INSERT INTO resource_reservation VALUES (?, ?, ?, ?)", expected_rows)
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    setup.close()

    original_connect = sqlite3.connect
    injected = False

    class ReconstructionFailureConnection(sqlite3.Connection):
        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
            /,
        ) -> sqlite3.Cursor:
            nonlocal injected
            normalized = " ".join(statement.split()).upper()
            if not injected and normalized.startswith(failure_prefix):
                injected = True
                raise sqlite3.OperationalError("injected reconstruction-step failure")
            return super().execute(statement, parameters)

    def connect_with_failure(*args: object, **kwargs: object) -> sqlite3.Connection:
        kwargs["factory"] = ReconstructionFailureConnection
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect_with_failure)

    with pytest.raises(sqlite3.OperationalError, match="injected reconstruction-step failure"):
        SQLiteResourceGovernor(database, 10_000)

    if not injected:
        pytest.fail(f"migration did not reach injected step: {failure_prefix}")

    verification = original_connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute(
            "SELECT * FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
        temporary_table = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation_v2'"
        ).fetchone()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_rows == sorted(expected_rows)  # noqa: S101
    assert temporary_table is None  # noqa: S101
