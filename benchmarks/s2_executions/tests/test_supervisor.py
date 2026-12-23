# ruff: noqa: S101
"""Contrats de santé et de nettoyage du thread de surveillance."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from benchmarks.s2_executions import store
from benchmarks.s2_executions.lifecycle import WorkerExitStatusUnavailableError
from benchmarks.s2_executions.supervisor import Supervisor, WorkerHandle
from benchmarks.s2_executions.worker_backend import WorkerLaunchSpec


class FakeLifecycle:
    def __init__(
        self,
        *,
        running: bool = False,
        active: int = 0,
        alive_error: Exception | None = None,
        alive_entered: threading.Event | None = None,
        alive_release: threading.Event | None = None,
        wait_error: Exception | None = None,
        memory_mb: float = 0.0,
        memory_usage_source: str = "process_tree_rss",
    ) -> None:
        self.running = running
        self.pid_value = 4242
        self.active = active
        self.alive_error = alive_error
        self.alive_entered = alive_entered
        self.alive_release = alive_release
        self.wait_error = wait_error
        self.memory_mb = memory_mb
        self.memory_usage_source = memory_usage_source
        self.wait_calls = 0
        self.terminate_calls = 0
        self.close_calls = 0
        self.empty_wait_calls = 0
        self.unit_name: str | None = None
        self.control_group: str | None = None
        self.expected_supervisor_unit: str | None = None

    @property
    def pid(self) -> int:
        return self.pid_value

    @property
    def returncode(self) -> int | None:
        return None if self.running else 0

    def alive(self) -> bool:
        if self.alive_entered is not None and self.alive_release is not None:
            self.alive_entered.set()
            self.alive_release.wait()
        if self.alive_error is not None:
            raise self.alive_error
        return self.running

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        if self.wait_error is not None:
            raise self.wait_error
        self.running = False
        return 0

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.running = False
        self.active = 0

    def contains(self, pid: int) -> bool:
        return pid == 4242

    def active_processes(self) -> int:
        return self.active

    def wait_for_empty(self, timeout: float) -> bool:
        self.empty_wait_calls += 1
        return self.active == 0

    def memory_usage_mb(self) -> float:
        return self.memory_mb

    def close(self) -> None:
        if self.active != 0:
            raise RuntimeError("backend fermé avant vidange")
        self.close_calls += 1


def _handle(tmp_path: Path, lifecycle: FakeLifecycle) -> WorkerHandle:
    return WorkerHandle(
        worker_id="worker-instance",
        worker_label="worker",
        lifecycle=lifecycle,  # type: ignore[arg-type]
        spawned_at=0.0,
        stats_path=tmp_path / "worker.stats.json",
        log_path=tmp_path / "worker.log",
    )


def _wait_until(predicate: Any, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class CapturingWorkerBackend:
    def __init__(self, lifecycle: FakeLifecycle) -> None:
        self.lifecycle = lifecycle
        self.spec: WorkerLaunchSpec | None = None

    def launch(self, spec: WorkerLaunchSpec) -> FakeLifecycle:
        self.spec = spec
        return self.lifecycle


def test_supervisor_spawn_uses_injected_worker_backend(tmp_path: Path) -> None:
    worker_lifecycle = FakeLifecycle(running=True, active=1)
    backend = CapturingWorkerBackend(worker_lifecycle)
    generation_id = "a" * 32
    owner_unit = f"sensoriq-supervisor-{generation_id}.service"
    supervisor = Supervisor(
        tmp_path / "queue.db",
        tmp_path / "work",
        worker_backend=backend,
        generation_id=generation_id,
        supervisor_unit_name=owner_unit,
    )

    handle = supervisor.spawn(
        "analysis-worker",
        max_jobs=3,
        idle_exit=4.0,
        os_limit_mb=256,
        os_mechanism="job_process_memory",
        die_with_parent=False,
    )

    assert backend.spec is not None
    assert backend.spec.worker_id == handle.worker_id
    assert backend.spec.worker_label == "analysis-worker"
    assert Path(backend.spec.command[0]).name.lower() in {"python", "python.exe"}
    assert backend.spec.command[1:3] == ("-m", "benchmarks.s2_executions.worker")
    assert "--worker-id" in backend.spec.command
    assert "--preimport" not in backend.spec.command
    assert all(backend.spec.command)
    assert not any("\x00" in argument for argument in backend.spec.command)
    assert handle.lifecycle is worker_lifecycle
    assert handle.generation_id == generation_id
    assert handle.supervisor_unit_name == owner_unit
    assert handle.unit_name is None
    assert handle.control_group is None
    assert handle.main_pid == worker_lifecycle.pid
    worker_lifecycle.pid_value = 9999
    assert handle.main_pid == 4242
    assert supervisor.handles == [handle]


def test_supervisor_spawn_binds_systemd_worker_identity_to_handle(tmp_path: Path) -> None:
    generation_id = "a" * 32
    owner_unit = f"sensoriq-supervisor-{generation_id}.service"
    worker_lifecycle = FakeLifecycle(running=True, active=1)

    class SystemdMetadataBackend(CapturingWorkerBackend):
        def launch(self, spec: WorkerLaunchSpec) -> FakeLifecycle:
            self.lifecycle.unit_name = f"sensoriq-worker-{generation_id}-{spec.worker_id}.service"
            self.lifecycle.control_group = (
                f"/user.slice/sensoriq-worker-{generation_id}-{spec.worker_id}.service"
            )
            self.lifecycle.expected_supervisor_unit = owner_unit
            return super().launch(spec)

    backend = SystemdMetadataBackend(worker_lifecycle)
    supervisor = Supervisor(
        tmp_path / "queue.db",
        tmp_path / "work",
        worker_backend=backend,
        generation_id=generation_id,
        supervisor_unit_name=owner_unit,
    )

    handle = supervisor.spawn("systemd-worker", die_with_parent=False)

    assert handle.generation_id == generation_id
    assert handle.supervisor_unit_name == owner_unit
    assert handle.unit_name == f"sensoriq-worker-{generation_id}-{handle.worker_id}.service"
    assert handle.control_group == f"/user.slice/{handle.unit_name}"
    assert handle.main_pid == worker_lifecycle.pid


def test_supervisor_spawn_rejects_partial_generation_owner_identity(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="fournis ensemble"):
        Supervisor(
            tmp_path / "queue.db",
            tmp_path / "work",
            generation_id="a" * 32,
        )


def test_supervisor_spawn_passes_configured_preimport(tmp_path: Path) -> None:
    worker_lifecycle = FakeLifecycle(running=True, active=1)
    backend = CapturingWorkerBackend(worker_lifecycle)
    supervisor = Supervisor(
        tmp_path / "queue.db",
        tmp_path / "work",
        worker_backend=backend,
    )

    supervisor.spawn(
        "preimport-worker",
        preimport="json,math",
        die_with_parent=False,
    )

    assert backend.spec is not None
    command = backend.spec.command
    assert command[command.index("--preimport") + 1] == "json,math"
    assert all(command)
    assert not any("\x00" in argument for argument in command)


@pytest.mark.parametrize(
    ("memory_source", "expected_mechanism", "expected_scope", "expects_rss_field"),
    [
        (
            "cgroup_memory_current",
            "cgroup_memory_watchdog",
            "mémoire courante du cgroup worker (memory.current)",
            False,
        ),
        (
            "process_tree_rss",
            "rss_watchdog",
            "somme RSS de l'arbre, échantillonnée",
            True,
        ),
    ],
)
def test_monitor_enforces_memory_limit_using_backend_metric(
    tmp_path: Path,
    memory_source: str,
    expected_mechanism: str,
    expected_scope: str,
    expects_rss_field: bool,
) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    lifecycle = FakeLifecycle(
        running=True,
        active=1,
        memory_mb=12.0,
        memory_usage_source=memory_source,
    )
    backend = CapturingWorkerBackend(lifecycle)
    supervisor = Supervisor(
        db,
        tmp_path / "work",
        sample_ms=1,
        mem_limit_mb=10,
        worker_backend=backend,
    )

    try:
        handle = supervisor.spawn("memory-limited-worker", die_with_parent=False)
        with store.connect(db) as conn:
            execution_id = store.enqueue(conn, "noop")
            claim = store.claim(conn, handle.worker_id)
            assert claim is not None
            assert claim.id == execution_id

        supervisor.start_monitor()
        assert _wait_until(
            lambda: (
                handle.killed
                and any(event.get("event") == "memory_exceeded" for event in handle.events)
            )
        )
        supervisor.stop_monitor()

        with store.connect(db) as conn:
            row = store.get(conn, execution_id)
        error = json.loads(row["error"])
        assert row["state"] == "failed"
        assert error["code"] == "resource.memory_exceeded"
        assert error["mechanism"] == expected_mechanism
        assert error["scope"] == expected_scope
        assert error["memory_source"] == memory_source
        assert error["memory_mb"] == 12
        assert error["limit_mb"] == 10
        assert ("rss_mb" in error) is expects_rss_field

        memory_event = next(
            event for event in handle.events if event.get("event") == "memory_exceeded"
        )
        assert memory_event["memory_source"] == memory_source
        assert memory_event["limit_mb"] == 10
        assert ("rss_mb" in memory_event) is expects_rss_field
        assert handle.peak_memory_mb == 12.0
        assert lifecycle.terminate_calls == 1
        assert supervisor.monitor_error is None
    finally:
        supervisor.close()


def test_monitor_startup_connection_failure_is_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.s2_executions.supervisor as supervisor_module

    supervisor = Supervisor(tmp_path / "queue.db", tmp_path / "work")

    def fail_connect(*_args: object, **_kwargs: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("database unavailable")

    monkeypatch.setattr(supervisor_module.store, "connect", fail_connect)

    with pytest.raises(RuntimeError, match="démarrage"):
        supervisor.start_monitor()

    assert supervisor.monitor_error is not None
    assert "database unavailable" in supervisor.monitor_error


def test_monitor_loop_exception_is_exposed_to_caller(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    supervisor = Supervisor(db, tmp_path / "work", sample_ms=1, watch_deaths=False)
    supervisor.handles.append(_handle(tmp_path, FakeLifecycle(alive_error=RuntimeError("probe"))))

    supervisor.start_monitor()

    assert _wait_until(lambda: supervisor.monitor_error is not None)
    with pytest.raises(RuntimeError, match="a échoué"):
        supervisor.stop_monitor()


def test_stop_monitor_reports_thread_that_does_not_exit(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    entered = threading.Event()
    release = threading.Event()
    supervisor = Supervisor(db, tmp_path / "work", sample_ms=1)
    supervisor.handles.append(
        _handle(
            tmp_path,
            FakeLifecycle(
                running=True,
                active=1,
                alive_entered=entered,
                alive_release=release,
            ),
        )
    )

    supervisor.start_monitor()
    assert entered.wait(1)

    with pytest.raises(RuntimeError, match="ne s'est pas arrêté"):
        supervisor.stop_monitor(timeout=0.01)

    release.set()
    assert _wait_until(
        lambda: supervisor._monitor is not None and not supervisor._monitor.is_alive()
    )
    assert supervisor.monitor_error == "monitor_stop_timeout"


def test_root_exit_cleans_remaining_contained_processes_before_finalization(
    tmp_path: Path,
) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    with store.connect(db) as conn:
        execution_id = store.enqueue(conn, "noop")
        claim = store.claim(conn, "worker-instance")
        assert claim is not None
        assert claim.id == execution_id

    supervisor = Supervisor(db, tmp_path / "work", sample_ms=1, watch_deaths=True)
    lifecycle = FakeLifecycle(running=False, active=1)
    handle = _handle(tmp_path, lifecycle)
    supervisor.handles.append(handle)
    supervisor.start_monitor()

    assert _wait_until(lambda: handle.handled_death)
    supervisor.stop_monitor()

    with store.connect(db) as conn:
        assert store.get(conn, execution_id)["state"] == "failed"
    assert lifecycle.terminate_calls == 1
    assert lifecycle.empty_wait_calls == 1
    supervisor.close()
    assert lifecycle.close_calls == 1


def test_unknown_containment_state_prevents_orphan_finalization(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    with store.connect(db) as conn:
        execution_id = store.enqueue(conn, "noop")
        claim = store.claim(conn, "worker-instance")
        assert claim is not None
        assert claim.id == execution_id

    supervisor = Supervisor(db, tmp_path / "work", sample_ms=1, watch_deaths=True)
    lifecycle = FakeLifecycle(running=False, active=-1)
    supervisor.handles.append(_handle(tmp_path, lifecycle))
    supervisor.start_monitor()

    assert _wait_until(lambda: supervisor.monitor_error is not None)
    with store.connect(db) as conn:
        assert store.get(conn, execution_id)["state"] == "running"
    assert lifecycle.terminate_calls == 0
    assert lifecycle.close_calls == 0
    with pytest.raises(RuntimeError, match="a échoué"):
        supervisor.stop_monitor()


def test_kill_does_not_signal_group_after_root_exit_when_containment_is_empty(
    tmp_path: Path,
) -> None:
    supervisor = Supervisor(tmp_path / "unused.db", tmp_path / "work")
    lifecycle = FakeLifecycle(running=False, active=0)
    handle = _handle(tmp_path, lifecycle)

    supervisor.kill(handle, reason="test-after-exit")

    assert lifecycle.terminate_calls == 0
    assert lifecycle.empty_wait_calls == 0
    assert handle.killed
    assert handle.events[-1]["already_empty"] is True


def test_kill_requires_empty_containment_not_a_process_exit_code(
    tmp_path: Path,
) -> None:
    lifecycle = FakeLifecycle(
        running=True,
        active=1,
        wait_error=WorkerExitStatusUnavailableError(
            "ExecMainCode=0 : aucun code de terminaison disponible"
        ),
    )
    handle = _handle(tmp_path, lifecycle)
    supervisor = Supervisor(tmp_path / "unused.db", tmp_path / "work")

    supervisor.kill(handle, reason="systemd-missing-exit-metadata")

    assert lifecycle.wait_calls == 1
    assert lifecycle.terminate_calls == 1
    assert lifecycle.empty_wait_calls == 1
    assert lifecycle.active == 0
    assert handle.killed


def test_kill_releases_owner_only_after_root_exit_and_empty_containment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.s2_executions.supervisor as supervisor_module

    lifecycle = FakeLifecycle(running=True, active=1)
    handle = _handle(tmp_path, lifecycle)
    released: list[str] = []

    class FakeGovernor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def release_owner(self, owner_id: str) -> int:
            assert not lifecycle.running
            assert lifecycle.active == 0
            released.append(owner_id)
            return 1

    monkeypatch.setattr(supervisor_module, "SQLiteResourceGovernor", FakeGovernor)
    supervisor = Supervisor(
        tmp_path / "unused.db",
        tmp_path / "work",
        memory_budget_bytes=10_000,
    )
    supervisor.handles.append(handle)

    supervisor.kill(handle, reason="test")

    assert released == [handle.worker_id]
    assert handle.reservations_released
    assert lifecycle.terminate_calls == 1


def test_governed_worker_rejects_more_than_one_job_per_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import benchmarks.s2_executions.supervisor as supervisor_module

    class FakeGovernor:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

    monkeypatch.setattr(supervisor_module, "SQLiteResourceGovernor", FakeGovernor)
    supervisor = Supervisor(
        tmp_path / "unused.db",
        tmp_path / "work",
        memory_budget_bytes=10_000,
    )

    with pytest.raises(ValueError, match="une tâche par processus"):
        supervisor.spawn("invalid-worker", max_jobs=2)

    assert supervisor.handles == []


def test_pool_stops_after_repeated_worker_startup_failures_without_claiming_work(
    tmp_path: Path,
) -> None:
    db = tmp_path / "startup-failure.db"
    store.init_db(db)
    with store.connect(db) as conn:
        execution_id = store.enqueue(conn, "noop")

    supervisor = Supervisor(
        db,
        tmp_path / "work",
        memory_budget_bytes=10_000,
    )
    try:
        supervisor.start_pool(
            1,
            worker_prefix="broken-import",
            idle_exit=0.05,
            preimport="sensoriq_missing_worker_dependency_for_test",
        )

        with pytest.raises(RuntimeError, match="trois fois sans réclamer"):
            supervisor.wait_all(timeout=10)

        assert len(supervisor.handles) == 3
        assert supervisor._pool_no_progress_failures[0] == 3
        with store.connect(db) as conn:
            row = store.get(conn, execution_id)
            assert row["state"] == "queued"
            assert row["claim_count"] == 0
    finally:
        supervisor.close()


def test_supervisor_resolves_db_and_workdir_before_worker_launch(tmp_path: Path) -> None:
    relative_db = tmp_path / "queue.sqlite"
    relative_workdir = tmp_path / "work"
    supervisor = Supervisor(relative_db, relative_workdir)

    assert supervisor.db.is_absolute()
    assert supervisor.workdir.is_absolute()
    assert supervisor.objects_dir.is_absolute()
    assert supervisor.scratch_dir.is_absolute()
