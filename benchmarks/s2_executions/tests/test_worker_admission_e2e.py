"""Tests de bout en bout de l'admission mémoire entre vrais processus workers."""

from __future__ import annotations

import time
from pathlib import Path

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


def _make_run(tmp_path: Path, name: str) -> tuple[Run, Path, Path]:
    run = Run(
        tmp_path / name,
        QUICK,
        submission_budget_bytes=2 * MB,
    )
    db, workdir = run.fresh("queue")
    return run, db, workdir


def _submit_three_heavy(run: Run, db: Path) -> list[str]:
    with store.connect(db) as conn:
        return [
            run.submit(conn, "mem_hog", TASK_PARAMS.copy())
            for _ in range(WORKER_COUNT)
        ]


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
        assert _wait_until(
            lambda: (
                (lambda state: len(state[0]) == 3 and len(state[1]) == 2)(
                    _running_and_admitted(db)
                )
                and governor.snapshot()["active_heavy"] == 2
            )
        )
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
        assert _wait_until(
            lambda: (
                (lambda state: len(state[0]) == 3 and len(state[1]) == 2)(
                    _running_and_admitted(db)
                )
                and governor.snapshot()["active_heavy"] == 2
            )
        )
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
