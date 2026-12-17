# ruff: noqa: S101
"""Identité d'instance et isolation des workers supervisés."""

import sys
from pathlib import Path

import pytest
from benchmarks.s2_executions import store
from benchmarks.s2_executions.supervisor import Supervisor


def test_same_worker_label_gets_unique_identity_and_artifacts_across_supervisors(
    tmp_path: Path,
) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    workdir = tmp_path / "shared-workers"
    first = Supervisor(db, workdir)
    second = Supervisor(db, workdir)
    try:
        one = first.spawn("worker", idle_exit=0.1)
        two = second.spawn("worker", idle_exit=0.1)

        assert one.worker_id != two.worker_id
        assert one.worker_label == two.worker_label == "worker"
        assert one.stats_path != two.stats_path
        assert one.log_path != two.log_path
        assert one.stats_path.parent == workdir
        assert two.stats_path.parent == workdir

        assert first.wait_all(timeout=15)
        assert second.wait_all(timeout=15)

        one_stats = first.stats(one)
        two_stats = second.stats(two)
        assert one_stats["worker_id"] == two_stats["worker_id"] == "worker"
        assert one_stats["worker_instance_id"] == one.worker_id
        assert two_stats["worker_instance_id"] == two.worker_id
        assert one_stats["worker_instance_id"] != two_stats["worker_instance_id"]
    finally:
        first.close()
        second.close()


def test_worker_label_cannot_escape_workdir_when_naming_artifacts(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    workdir = tmp_path / "workers"
    supervisor = Supervisor(db, workdir)
    try:
        handle = supervisor.spawn("../outside", idle_exit=0.1)
        assert handle.stats_path.parent == workdir
        assert handle.log_path.parent == workdir
        assert ".." not in handle.stats_path.name
        assert ".." not in handle.log_path.name
        assert supervisor.wait_all(timeout=15)
        assert supervisor.stats(handle)["worker_id"] == "../outside"
    finally:
        supervisor.close()


@pytest.mark.skipif(sys.platform != "linux", reason="PR_SET_PDEATHSIG est propre à Linux")
def test_supervisor_rejects_parent_death_worker_spawn_from_non_main_thread(
    tmp_path: Path,
) -> None:
    import threading

    from benchmarks.s2_executions import store
    from benchmarks.s2_executions.supervisor import Supervisor

    db = tmp_path / "queue.db"
    store.init_db(db)
    supervisor = Supervisor(db, tmp_path / "workers")
    errors: list[BaseException] = []

    def spawn_from_background_thread() -> None:
        try:
            supervisor.spawn("background-thread", idle_exit=0.1, die_with_parent=True)
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=spawn_from_background_thread)
    try:
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive(), "le thread de test ne s'est pas terminé"
        assert len(errors) == 1
        assert isinstance(errors[0], RuntimeError)
        assert "thread principal" in str(errors[0])
        assert supervisor.handles == []
    finally:
        supervisor.close()


def test_supervisor_releases_sqlite_leases_only_after_worker_exit(tmp_path: Path) -> None:
    from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor
    from benchmarks.s2_executions.supervisor import WorkerHandle

    class FakeLifecycle:
        running = True

        def alive(self) -> bool:
            return self.running

        def wait(self, timeout: float | None = None) -> int:
            self.running = False
            return 0

        def close(self) -> None:
            pass

    database = tmp_path / "governor.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    governor.acquire(1_000, owner_id="worker-instance")
    governor.acquire(2_000, heavy=True, owner_id="worker-instance")
    lifecycle = FakeLifecycle()
    supervisor = Supervisor(
        tmp_path / "queue.db",
        tmp_path / "workers",
        resource_governor=governor,
    )
    handle = WorkerHandle(
        "worker-instance",
        "worker-label",
        lifecycle,
        0.0,
        tmp_path / "worker.stats.json",
        tmp_path / "worker.log",
    )

    try:
        supervisor.handles.append(handle)
        assert supervisor._release_worker_resources(handle) == 0
        assert governor.snapshot()["reserved_bytes"] == 3_000

        assert supervisor.wait_all(timeout=1)
        state = governor.snapshot()
        assert state["reserved_bytes"] == 0
        assert state["active_heavy"] == 0
    finally:
        supervisor.close()
