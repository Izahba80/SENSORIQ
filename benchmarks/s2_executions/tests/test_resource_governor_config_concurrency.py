"""Concurrent initialization tests for the SQLite resource governor configuration."""

import multiprocessing
import sqlite3
from pathlib import Path
from typing import Any


def _initialize_with_configuration(
    database: str,
    budget_fraction: float,
    start: Any,
    results: Any,
) -> None:
    from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor

    start.wait(timeout=10)
    try:
        SQLiteResourceGovernor(
            database,
            10_000,
            budget_fraction=budget_fraction,
        )
    except ValueError as error:
        results.put(("rejected", str(error)))
    else:
        results.put(("initialized", budget_fraction))


def test_concurrent_initialization_rejects_conflicting_configuration(
    tmp_path: Path,
) -> None:
    database = tmp_path / "concurrent-config.db"
    context = multiprocessing.get_context("spawn")
    start = context.Barrier(2)
    results = context.Queue()
    processes = [
        context.Process(
            target=_initialize_with_configuration,
            args=(str(database), fraction, start, results),
        )
        for fraction in (0.6, 0.5)
    ]

    try:
        for process in processes:
            process.start()

        outcomes = [results.get(timeout=15) for _ in processes]

        for process in processes:
            process.join(timeout=10)
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
    finally:
        start.abort()
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
        results.close()
        results.join_thread()

    statuses = sorted(outcome[0] for outcome in outcomes)
    if statuses != ["initialized", "rejected"]:
        raise AssertionError(f"unexpected initialization outcomes: {outcomes!r}")

    if any(process.exitcode != 0 for process in processes):
        raise AssertionError(
            f"configuration initializer exited unexpectedly: "
            f"{[process.exitcode for process in processes]!r}"
        )

    connection = sqlite3.connect(database)
    try:
        configuration = connection.execute(
            "SELECT available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config WHERE singleton = 1"
        ).fetchone()
        reservations = connection.execute(
            "SELECT COUNT(*) FROM resource_reservation"
        ).fetchone()[0]
    finally:
        connection.close()

    if configuration not in {(10_000, 6_000, 2), (10_000, 5_000, 2)}:
        raise AssertionError(f"invalid persisted governor configuration: {configuration!r}")
    if reservations != 0:
        raise AssertionError(f"unexpected reservation rows after initialization: {reservations}")
