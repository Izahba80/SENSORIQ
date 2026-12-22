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


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_capture_supervisor_identity_requires_systemd_main_pid_and_cgroup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        capture_current_supervisor_identity,
        worker_unit_name,
    )

    generation_id = "a" * 32
    pid = 4321
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    process_root = tmp_path / str(pid)
    process_root.mkdir()
    stat_fields = ["S", *(["0"] * 18), "12345"]
    (process_root / "stat").write_text(
        f"{pid} (python supervisor) {' '.join(stat_fields)}", encoding="ascii"
    )
    (process_root / "cgroup").write_text(f"0::{control_group}\n", encoding="utf-8")
    (process_root / "status").write_text(
        f"Name:\tpython\nUid:\t{uid} {uid} {uid} {uid}\n",
        encoding="ascii",
    )

    class FakeRunner:
        def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
            assert args[0] == "systemctl"
            assert f"sensoriq-supervisor-{generation_id}.service" in args
            assert timeout > 0
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\nActiveState=active\nSubState=running\n"
                f"ControlGroup={control_group}\n",
                "",
            )

    monkeypatch.setattr(os, "getpid", lambda: pid)
    monkeypatch.setattr(os, "geteuid", lambda: uid)

    identity = capture_current_supervisor_identity(
        generation_id,
        runner=FakeRunner(),
        proc_root=tmp_path,
    )

    assert identity.generation_id == generation_id
    assert identity.unit_name == f"sensoriq-supervisor-{generation_id}.service"
    assert identity.main_pid == pid
    assert identity.control_group == control_group
    assert identity.uid == uid
    assert identity.process_start_time_ticks == 12345
    assert identity.worker_unit_name("b" * 32) == worker_unit_name(generation_id, "b" * 32)


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_capture_supervisor_identity_rejects_main_pid_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentityError,
        capture_current_supervisor_identity,
    )

    generation_id = "c" * 32
    pid = 4321
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    process_root = tmp_path / str(pid)
    process_root.mkdir()
    stat_fields = ["S", *(["0"] * 18), "12345"]
    (process_root / "stat").write_text(
        f"{pid} (python supervisor) {' '.join(stat_fields)}", encoding="ascii"
    )
    (process_root / "cgroup").write_text(f"0::{control_group}\n", encoding="utf-8")
    (process_root / "status").write_text(
        f"Name:\tpython\nUid:\t{uid} {uid} {uid} {uid}\n",
        encoding="ascii",
    )

    class FakeRunner:
        def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID=9876\nActiveState=active\nSubState=running\n"
                f"ControlGroup={control_group}\n",
                "",
            )

    monkeypatch.setattr(os, "getpid", lambda: pid)
    monkeypatch.setattr(os, "geteuid", lambda: uid)

    with pytest.raises(SupervisorIdentityError, match="MainPID"):
        capture_current_supervisor_identity(
            generation_id,
            runner=FakeRunner(),
            proc_root=tmp_path,
        )


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_capture_supervisor_identity_rejects_process_cgroup_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentityError,
        capture_current_supervisor_identity,
    )

    generation_id = "d" * 32
    pid = 4321
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    process_root = tmp_path / str(pid)
    process_root.mkdir()
    stat_fields = ["S", *(["0"] * 18), "12345"]
    (process_root / "stat").write_text(
        f"{pid} (python supervisor) {' '.join(stat_fields)}", encoding="ascii"
    )
    (process_root / "cgroup").write_text(f"0::{control_group}\n", encoding="utf-8")
    (process_root / "status").write_text(
        f"Name:\tpython\nUid:\t{uid} {uid} {uid} {uid}\n",
        encoding="ascii",
    )

    class FakeRunner:
        def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\nActiveState=active\nSubState=running\n"
                "ControlGroup=/user.slice/unrelated.service\n",
                "",
            )

    monkeypatch.setattr(os, "getpid", lambda: pid)
    monkeypatch.setattr(os, "geteuid", lambda: uid)

    with pytest.raises(SupervisorIdentityError, match="ControlGroup"):
        capture_current_supervisor_identity(
            generation_id,
            runner=FakeRunner(),
            proc_root=tmp_path,
        )


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_capture_supervisor_identity_rejects_pid_reuse_during_inspection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import os
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentityError,
        capture_current_supervisor_identity,
    )

    generation_id = "e" * 32
    pid = 4321
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    process_root = tmp_path / str(pid)
    process_root.mkdir()
    stat_file = process_root / "stat"

    def stat_content(start_time: str) -> str:
        fields = ["S", *(["0"] * 18), start_time]
        return f"{pid} (python supervisor) {' '.join(fields)}"

    stat_file.write_text(stat_content("12345"), encoding="ascii")
    (process_root / "cgroup").write_text(f"0::{control_group}\n", encoding="utf-8")
    (process_root / "status").write_text(
        f"Name:\tpython\nUid:\t{uid} {uid} {uid} {uid}\n",
        encoding="ascii",
    )

    class FakeRunner:
        def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
            stat_file.write_text(stat_content("12346"), encoding="ascii")
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\nActiveState=active\nSubState=running\n"
                f"ControlGroup={control_group}\n",
                "",
            )

    monkeypatch.setattr(os, "getpid", lambda: pid)
    monkeypatch.setattr(os, "geteuid", lambda: uid)

    with pytest.raises(SupervisorIdentityError, match="identité du processus"):
        capture_current_supervisor_identity(
            generation_id,
            runner=FakeRunner(),
            proc_root=tmp_path,
        )


@pytest.mark.parametrize("generation_id", ["", "../bad", "A" * 32, "a" * 31])
def test_supervisor_unit_name_rejects_noncanonical_generation_ids(
    generation_id: str,
) -> None:
    from benchmarks.s2_executions.supervisor_identity import supervisor_unit_name

    with pytest.raises(ValueError, match="generation_id"):
        supervisor_unit_name(generation_id)


def test_worker_unit_name_rejects_noncanonical_worker_uuid() -> None:
    from benchmarks.s2_executions.supervisor_identity import worker_unit_name

    with pytest.raises(ValueError, match="worker_uuid"):
        worker_unit_name("a" * 32, "../worker")


def _write_process_snapshot(
    proc_root: Path,
    *,
    pid: int,
    uid: int,
    control_group: str,
    start_time: int,
) -> Path:
    process_root = proc_root / str(pid)
    process_root.mkdir(parents=True, exist_ok=True)
    stat_fields = ["S", *(["0"] * 18), str(start_time)]
    (process_root / "stat").write_text(
        f"{pid} (python supervisor) {' '.join(stat_fields)}",
        encoding="ascii",
    )
    (process_root / "cgroup").write_text(
        f"0::{control_group}\\n",
        encoding="utf-8",
    )
    (process_root / "status").write_text(
        f"Name:\\tpython\\nUid:\\t{uid} {uid} {uid} {uid}\\n",
        encoding="ascii",
    )
    return process_root / "stat"


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_inspect_supervisor_identity_returns_the_verified_remote_main_pid(
    tmp_path: Path,
) -> None:
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        inspect_supervisor_identity,
    )

    generation_id = "f" * 32
    pid = 8765
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    _write_process_snapshot(
        tmp_path,
        pid=pid,
        uid=uid,
        control_group=control_group,
        start_time=54321,
    )

    class FakeRunner:
        def run(
            self,
            args: Sequence[str],
            *,
            timeout: float,
        ) -> subprocess.CompletedProcess[str]:
            assert args[0] == "systemctl"
            assert f"sensoriq-supervisor-{generation_id}.service" in args
            assert timeout > 0
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\\nActiveState=active\\nSubState=running\\n"
                f"ControlGroup={control_group}\\n",
                "",
            )

    identity = inspect_supervisor_identity(
        generation_id,
        runner=FakeRunner(),
        proc_root=tmp_path,
    )

    assert identity.generation_id == generation_id
    assert identity.main_pid == pid
    assert identity.uid == uid
    assert identity.control_group == control_group
    assert identity.process_start_time_ticks == 54321


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_inspect_supervisor_identity_rejects_inactive_or_mismatched_units(
    tmp_path: Path,
) -> None:
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentityError,
        inspect_supervisor_identity,
    )

    generation_id = "1" * 32
    pid = 8765
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    _write_process_snapshot(
        tmp_path,
        pid=pid,
        uid=uid,
        control_group=control_group,
        start_time=54321,
    )

    class InactiveRunner:
        def run(
            self,
            args: Sequence[str],
            *,
            timeout: float,
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\\nActiveState=inactive\\nSubState=dead\\n"
                f"ControlGroup={control_group}\\n",
                "",
            )

    class WrongCgroupRunner:
        def run(
            self,
            args: Sequence[str],
            *,
            timeout: float,
        ) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\\nActiveState=active\\nSubState=running\\n"
                "ControlGroup=/user.slice/unrelated.service\\n",
                "",
            )

    with pytest.raises(SupervisorIdentityError, match="non active"):
        inspect_supervisor_identity(
            generation_id,
            runner=InactiveRunner(),
            proc_root=tmp_path,
        )
    with pytest.raises(SupervisorIdentityError, match="ControlGroup"):
        inspect_supervisor_identity(
            generation_id,
            runner=WrongCgroupRunner(),
            proc_root=tmp_path,
        )


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_inspect_supervisor_identity_rejects_pid_reuse_during_lookup(
    tmp_path: Path,
) -> None:
    import subprocess
    from collections.abc import Sequence

    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentityError,
        inspect_supervisor_identity,
    )

    generation_id = "2" * 32
    pid = 8765
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    _write_process_snapshot(
        tmp_path,
        pid=pid,
        uid=uid,
        control_group=control_group,
        start_time=54321,
    )

    class ReusingPidRunner:
        calls = 0

        def run(
            self,
            args: Sequence[str],
            *,
            timeout: float,
        ) -> subprocess.CompletedProcess[str]:
            self.calls += 1
            if self.calls == 2:
                _write_process_snapshot(
                    tmp_path,
                    pid=pid,
                    uid=uid,
                    control_group=control_group,
                    start_time=54322,
                )
            return subprocess.CompletedProcess(
                list(args),
                0,
                f"MainPID={pid}\\nActiveState=active\\nSubState=running\\n"
                f"ControlGroup={control_group}\\n",
                "",
            )

    with pytest.raises(SupervisorIdentityError, match="identité du MainPID"):
        inspect_supervisor_identity(
            generation_id,
            runner=ReusingPidRunner(),
            proc_root=tmp_path,
        )


@pytest.mark.skipif(sys.platform != "linux", reason="l'identité systemd exige Linux")
def test_verify_supervisor_process_identity_detects_stale_snapshot(
    tmp_path: Path,
) -> None:
    from benchmarks.s2_executions.supervisor_identity import (
        SupervisorIdentity,
        SupervisorIdentityError,
        supervisor_unit_name,
        verify_supervisor_process_identity,
    )

    generation_id = "3" * 32
    pid = 8765
    uid = 1000
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    _write_process_snapshot(
        tmp_path,
        pid=pid,
        uid=uid,
        control_group=control_group,
        start_time=54321,
    )
    identity = SupervisorIdentity(
        generation_id,
        supervisor_unit_name(generation_id),
        pid,
        control_group,
        uid,
        54320,
    )
    with pytest.raises(SupervisorIdentityError, match="modifiée"):
        verify_supervisor_process_identity(identity, proc_root=tmp_path)
