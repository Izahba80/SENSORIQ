"""Tests d'intégrité des réservations persistées et des limites SQLite."""

import sqlite3
import unittest
from pathlib import Path

from benchmarks.s2_executions.resource_governor import (
    ResourceGovernor,
    SQLiteResourceGovernor,
)

import pytest

SQLITE_INTEGER_MAX = (1 << 63) - 1


def test_governors_reject_memory_capacity_outside_sqlite_integer_range(
    tmp_path: Path,
) -> None:
    available_memory_bytes = SQLITE_INTEGER_MAX + 1
    with pytest.raises(ValueError, match="représentable par SQLite"):
        ResourceGovernor(available_memory_bytes)
    with pytest.raises(ValueError, match="représentable par SQLite"):
        SQLiteResourceGovernor(tmp_path / "capacity-overflow.db", available_memory_bytes)


def test_governor_accepts_maximum_sqlite_integer_capacity_without_float_rounding() -> None:
    governor = ResourceGovernor(SQLITE_INTEGER_MAX, budget_fraction=1.0)

    unittest.TestCase().assertEqual(governor.budget_bytes, SQLITE_INTEGER_MAX)


def test_budget_fraction_preserves_existing_float_rounding() -> None:
    governor = ResourceGovernor(10_000, budget_fraction=0.60)

    unittest.TestCase().assertEqual(governor.budget_bytes, 6_000)


def test_governors_reject_heavy_limit_outside_sqlite_integer_range(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="représentable par SQLite"):
        ResourceGovernor(10_000, max_heavy=SQLITE_INTEGER_MAX + 1)
    with pytest.raises(ValueError, match="représentable par SQLite"):
        SQLiteResourceGovernor(
            tmp_path / "heavy-overflow.db", 10_000, max_heavy=SQLITE_INTEGER_MAX + 1
        )


def test_governors_reject_memory_estimate_outside_sqlite_integer_range(
    tmp_path: Path,
) -> None:
    estimated_bytes = SQLITE_INTEGER_MAX + 1
    governors = (
        ResourceGovernor(10_000),
        SQLiteResourceGovernor(tmp_path / "estimate-overflow.db", 10_000),
    )
    for governor in governors:
        with pytest.raises(ValueError, match="représentable par SQLite"):
            governor.acquire(estimated_bytes)


@pytest.mark.parametrize(
    ("column", "invalid_value"),
    [
        ("estimated_bytes", -1),
        ("heavy", 2),
        ("lease_id", ""),
        ("owner_id", ""),
    ],
)
def test_startup_rejects_invalid_persisted_reservations_without_data_loss(
    tmp_path: Path, column: str, invalid_value: object
) -> None:
    database = tmp_path / f"invalid-{column}.db"
    SQLiteResourceGovernor(database, 10_000)
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            "INSERT INTO resource_reservation "
            "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
            ("lease-invalid", 100, 0, "worker"),
        )
        update_queries = {
            "estimated_bytes": "UPDATE resource_reservation SET estimated_bytes = ? WHERE lease_id = ?",
            "heavy": "UPDATE resource_reservation SET heavy = ? WHERE lease_id = ?",
            "lease_id": "UPDATE resource_reservation SET lease_id = ? WHERE lease_id = ?",
            "owner_id": "UPDATE resource_reservation SET owner_id = ? WHERE lease_id = ?",
        }
        connection.execute(
            update_queries[column], (invalid_value, "lease-invalid")
        )
        connection.commit()
        before = connection.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id FROM resource_reservation"
        ).fetchall()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="valeurs ou types"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id FROM resource_reservation"
        ).fetchall()
    finally:
        verification.close()
    unittest.TestCase().assertEqual(after, before)


@pytest.mark.parametrize(
    ("reservations", "budget_fraction", "max_heavy"),
    [
        ([(6_001, 0)], 0.60, 2),
        ([(0, 1), (0, 1), (0, 1)], 0.60, 2),
    ],
)
def test_startup_rejects_reservations_over_configured_capacity_without_data_loss(
    tmp_path: Path,
    reservations: list[tuple[int, int]],
    budget_fraction: float,
    max_heavy: int,
) -> None:
    database = tmp_path / "over-capacity.db"
    SQLiteResourceGovernor(database, 10_000, budget_fraction=budget_fraction, max_heavy=max_heavy)
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.executemany(
            "INSERT INTO resource_reservation "
            "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
            [
                (f"lease-{index}", estimated_bytes, heavy, f"worker-{index}")
                for index, (estimated_bytes, heavy) in enumerate(reservations)
            ],
        )
        connection.commit()
        before = connection.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id "
            "FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="limites mémoire ou de tâches lourdes"):
        SQLiteResourceGovernor(
            database, 10_000, budget_fraction=budget_fraction, max_heavy=max_heavy
        )

    verification = sqlite3.connect(database)
    try:
        after = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id "
            "FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
    finally:
        verification.close()
    unittest.TestCase().assertEqual(after, before)


def test_snapshot_and_admission_fail_closed_after_external_reservation_corruption(
    tmp_path: Path,
) -> None:
    database = tmp_path / "runtime-corruption.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    connection = sqlite3.connect(database)
    try:
        connection.execute("PRAGMA ignore_check_constraints = ON")
        connection.execute(
            "INSERT INTO resource_reservation "
            "(lease_id, estimated_bytes, heavy, owner_id) VALUES ('bad', -1, 0, 'worker')"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="valeurs ou types invalides"):
        governor.snapshot()
    with pytest.raises(RuntimeError, match="valeurs ou types invalides"):
        governor.acquire(0)
