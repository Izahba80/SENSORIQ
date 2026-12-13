# ruff: noqa: S101
"""Identité d'instance et isolation des workers supervisés."""

from pathlib import Path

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
