"""Tests du contrat backend consommé par le superviseur."""

# ruff: noqa: S101

from __future__ import annotations

from pathlib import Path

from benchmarks.s2_executions import store
from benchmarks.s2_executions.supervisor import Supervisor, WorkerHandle


class FakeLifecycle:
    def __init__(self, *, running: bool = True, memory_mb: float = 0.0) -> None:
        self.running = running
        self.memory_mb = memory_mb
        self.terminate_calls = 0
        self.wait_calls = 0
        self.close_calls = 0
        self.active_count = 1 if running else 0
        self.empty_wait_calls = 0

    @property
    def pid(self) -> int:
        return 4242

    @property
    def returncode(self) -> int | None:
        return None if self.running else 0

    def alive(self) -> bool:
        return self.running

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        self.running = False
        self.active_count = 0
        return 0

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.running = False
        self.active_count = 0

    def active_processes(self) -> int:
        return self.active_count

    def wait_for_empty(self, timeout: float) -> bool:
        self.empty_wait_calls += 1
        return self.active_count == 0

    def contains(self, pid: int) -> bool:
        return pid == 4242

    def memory_usage_mb(self) -> float:
        return self.memory_mb

    def close(self) -> None:
        self.close_calls += 1


def _handle(tmp_path: Path, lifecycle: FakeLifecycle) -> WorkerHandle:
    return WorkerHandle(
        worker_id="worker-instance",
        worker_label="worker",
        lifecycle=lifecycle,
        spawned_at=0.0,
        stats_path=tmp_path / "worker.stats.json",
        log_path=tmp_path / "worker.log",
    )


def test_supervisor_kill_delegates_full_stop_and_wait_to_lifecycle(tmp_path: Path) -> None:
    lifecycle = FakeLifecycle()
    supervisor = Supervisor(tmp_path / "unused.db", tmp_path / "work")
    handle = _handle(tmp_path, lifecycle)

    supervisor.kill(handle, reason="test")

    assert lifecycle.terminate_calls == 1
    assert lifecycle.wait_calls == 1
    assert lifecycle.empty_wait_calls == 1
    assert not handle.alive()
    assert handle.killed
    assert handle.events[-1]["reason"] == "test"


def test_supervisor_close_stops_active_worker_before_releasing_handle(tmp_path: Path) -> None:
    lifecycle = FakeLifecycle(running=True)
    database = tmp_path / "queue.db"
    store.init_db(database)
    supervisor = Supervisor(database, tmp_path / "work")
    handle = _handle(tmp_path, lifecycle)
    supervisor.handles.append(handle)

    supervisor.close()

    assert lifecycle.terminate_calls == 1
    assert lifecycle.wait_calls == 1
    assert lifecycle.close_calls == 1
    assert lifecycle.empty_wait_calls == 1
    assert not lifecycle.running


def test_worker_handle_delegates_liveness_to_backend(tmp_path: Path) -> None:
    lifecycle = FakeLifecycle(running=False)
    handle = _handle(tmp_path, lifecycle)

    assert not handle.alive()
    assert handle.lifecycle.memory_usage_mb() == 0.0
