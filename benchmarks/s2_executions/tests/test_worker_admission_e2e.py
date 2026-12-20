# ruff: noqa: S101
"""Tests de bout en bout de l'admission mémoire entre vrais processus workers."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from benchmarks.s2_executions import store
from benchmarks.s2_executions.scenarios import QUICK, Run

MB = 1024 * 1024
WORKER_COUNT = 3
TASK_PARAMS = {"max_mb": 1, "chunk_mb": 1, "delay_ms": 1800}


def _wait_until(predicate, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


def _running_and_admitted(db: Path) -> tuple[list[str], set[str]]:
    with store.connect(db) as conn:
        running = [
            row["id"] for row in conn.execute("SELECT id FROM execution WHERE state='running'")
        ]
        admitted = {row["execution_id"] for row in conn.execute("SELECT execution_id FROM run_log")}
    return running, admitted


def _three_workers_claimed_two_admitted(db: Path, governor: Any) -> bool:
    running, admitted = _running_and_admitted(db)
    return len(running) == 3 and len(admitted) == 2 and governor.snapshot()["active_heavy"] == 2


def _make_run(tmp_path: Path, name: str) -> tuple[Run, Path, Path]:
    run = Run(
        tmp_path / name,
        QUICK,
        # Budget synthétique assez large pour le RSS de base des workers réels.
        submission_budget_bytes=512 * MB,
    )
    db, workdir = run.fresh("queue")
    return run, db, workdir


def _submit_three_heavy(run: Run, db: Path) -> list[str]:
    with store.connect(db) as conn:
        return [run.submit(conn, "mem_hog", TASK_PARAMS.copy()) for _ in range(WORKER_COUNT)]


def _start_three_workers(run: Run, db: Path, workdir: Path):
    supervisor = run.new_supervisor(db, workdir)
    handles = supervisor.start_pool(
        WORKER_COUNT,
        worker_prefix="heavy-admission",
        idle_exit=0.2,
        heartbeat_s=0.05,
        cancel_poll_ms=20,
        poll_ms=10,
    )
    return supervisor, handles


def test_three_real_workers_serialize_heavy_admission_and_release_after_completion(
    tmp_path: Path,
) -> None:
    run, db, workdir = _make_run(tmp_path, "heavy-admission-completion")
    execution_ids = _submit_three_heavy(run, db)
    supervisor, _handles = _start_three_workers(run, db, workdir)
    governor = supervisor.resource_governor
    assert governor is not None

    try:
        # Tous les workers ont claimé ; deux seulement ont franchi l'admission.
        assert _wait_until(lambda: _three_workers_claimed_two_admitted(db, governor))
        waiting_ids = set(execution_ids) - _running_and_admitted(db)[1]
        assert len(waiting_ids) == 1
        waiting_id = waiting_ids.pop()
        with store.connect(db) as conn:
            assert store.get(conn, waiting_id)["state"] == "running"

        assert supervisor.wait_all(timeout=30)

        with store.connect(db) as conn:
            states = [store.get(conn, execution_id)["state"] for execution_id in execution_ids]
            run_log_count = conn.execute("SELECT count(*) FROM run_log").fetchone()[0]
        snapshot = governor.snapshot()
        assert states == ["succeeded", "succeeded", "succeeded"]
        assert run_log_count == 3
        assert snapshot["reserved_bytes"] == 0
        assert snapshot["active_heavy"] == 0
    finally:
        supervisor.close()


def test_cancellation_of_third_real_worker_during_heavy_admission_releases_no_lease(
    tmp_path: Path,
) -> None:
    run, db, workdir = _make_run(tmp_path, "heavy-admission-cancellation")
    execution_ids = _submit_three_heavy(run, db)
    supervisor, _handles = _start_three_workers(run, db, workdir)
    governor = supervisor.resource_governor
    assert governor is not None

    try:
        assert _wait_until(lambda: _three_workers_claimed_two_admitted(db, governor))
        admitted_ids = _running_and_admitted(db)[1]
        waiting_ids = set(execution_ids) - admitted_ids
        assert len(waiting_ids) == 1
        waiting_id = waiting_ids.pop()

        with store.connect(db) as conn:
            assert store.request_cancel(conn, waiting_id) in {"running", "cancelled"}

        assert _wait_until(
            lambda: _state_is(db, waiting_id, "cancelled"),
            timeout=5,
        )
        assert supervisor.wait_all(timeout=30)

        with store.connect(db) as conn:
            states = {
                execution_id: store.get(conn, execution_id)["state"]
                for execution_id in execution_ids
            }
            run_log_ids = {
                row["execution_id"] for row in conn.execute("SELECT execution_id FROM run_log")
            }
        snapshot = governor.snapshot()
        assert states[waiting_id] == "cancelled"
        assert sum(state == "succeeded" for state in states.values()) == 2
        assert waiting_id not in run_log_ids
        assert len(run_log_ids) == 2
        assert snapshot["reserved_bytes"] == 0
        assert snapshot["active_heavy"] == 0
    finally:
        supervisor.close()


def _state_is(db: Path, execution_id: str, expected: str) -> bool:
    with store.connect(db) as conn:
        return store.get(conn, execution_id)["state"] == expected


def test_killing_an_admitted_worker_releases_owner_after_containment_is_empty(
    tmp_path: Path,
) -> None:
    run, db, workdir = _make_run(tmp_path, "heavy-admission-worker-death")
    with store.connect(db) as conn:
        execution_id = run.submit(
            conn,
            "mem_hog",
            {"max_mb": 1, "chunk_mb": 1, "delay_ms": 30_000},
        )
    supervisor = run.new_supervisor(db, workdir)
    governor = supervisor.resource_governor
    assert governor is not None
    handle = supervisor.spawn(
        "admitted-worker",
        max_jobs=1,
        idle_exit=0,
        heartbeat_s=0.05,
        cancel_poll_ms=20,
        poll_ms=10,
    )

    try:

        def admitted_and_running() -> bool:
            snapshot = governor.snapshot()
            with store.connect(db) as conn:
                row = store.get(conn, execution_id)
                run_log_count = conn.execute(
                    "SELECT count(*) FROM run_log WHERE execution_id = ?",
                    (execution_id,),
                ).fetchone()[0]
            return (
                row["state"] == "running"
                and run_log_count == 1
                and snapshot["reserved_bytes"] > MB
                and snapshot["active_heavy"] == 1
            )

        assert _wait_until(admitted_and_running, timeout=10)
        assert handle.lifecycle.alive()

        supervisor.kill(handle, reason="e2e_kill_after_admission")

        assert not handle.lifecycle.alive()
        assert handle.lifecycle.active_processes() == 0
        assert handle.reservations_released
        assert governor.snapshot()["reserved_bytes"] == 0
        assert governor.snapshot()["active_heavy"] == 0

        # La mort a libéré la mémoire, mais l'état SQL reste running jusqu'à la récolte.
        with store.connect(db) as conn:
            assert store.get(conn, execution_id)["state"] == "running"
        assert supervisor.wait_all(timeout=5)

        with store.connect(db) as conn:
            row = store.get(conn, execution_id)
        assert row["state"] == "failed"
        assert json.loads(row["error"])["code"] == "orphaned"
        assert row["result_sha256"] is None
        assert governor.snapshot()["reserved_bytes"] == 0
    finally:
        supervisor.close()
