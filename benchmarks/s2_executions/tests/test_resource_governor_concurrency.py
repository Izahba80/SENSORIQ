# ruff: noqa: S101

"""Concurrent process admission tests for the SQLite resource governor."""

import multiprocessing
from pathlib import Path
from typing import Any

from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def _race_for_memory_budget(
    database: str,
    start: Any,
    release: Any,
    results: Any,
    worker_id: str,
) -> None:
    governor = SQLiteResourceGovernor(database, 10_000)
    start.wait(timeout=10)
    try:
        lease = governor.acquire(4_000, timeout=0.5, owner_id=worker_id)
    except TimeoutError:
        results.put(("timeout", worker_id))
        return

    results.put(("acquired", worker_id))
    if not release.wait(timeout=10):
        raise TimeoutError("parent did not release the winning reservation")
    lease.release()


def test_simultaneous_process_admissions_cannot_exceed_memory_budget(
    tmp_path: Path,
) -> None:
    database = str(tmp_path / "simultaneous-admission.db")
    context = multiprocessing.get_context("spawn")
    start = context.Barrier(2)
    release = context.Event()
    results = context.Queue()
    processes = [
        context.Process(
            target=_race_for_memory_budget,
            args=(database, start, release, results, f"worker-{index}"),
        )
        for index in range(2)
    ]

    for process in processes:
        process.start()

    try:
        outcomes = [results.get(timeout=15) for _ in processes]
    finally:
        release.set()
        for process in processes:
            process.join(timeout=10)
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
        results.close()
        results.join_thread()

    assert sorted(status for status, _worker in outcomes) == ["acquired", "timeout"]
    assert all(process.exitcode == 0 for process in processes)

    governor = SQLiteResourceGovernor(database, 10_000)
    state = governor.snapshot()
    assert state["reserved_bytes"] == 0
    assert state["remaining_bytes"] == state["budget_bytes"]
    assert state["active_heavy"] == 0
