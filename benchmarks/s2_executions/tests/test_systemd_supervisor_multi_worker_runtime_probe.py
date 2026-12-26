# ruff: noqa: S101
from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.supervisor_rpc import JsonValue
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    spawn_workers_concurrently,
    stop_unit_and_wait,
    unit_is_unloaded_and_cgroup_absent,
    wait_unit_terminated,
    worker_identity,
)
from benchmarks.s2_executions.systemd_supervisor_runtime_probe import UnitState, WorkerProbe

GENERATION_ID = "a" * 32
SUPERVISOR_UNIT = f"sensoriq-supervisor-{GENERATION_ID}.service"
WORKER_UUID = "b" * 32


def _dto() -> dict[str, JsonValue]:
    return {
        "generation_id": GENERATION_ID,
        "supervisor_unit_name": SUPERVISOR_UNIT,
        "worker_uuid": WORKER_UUID,
        "worker_label": "runtime-probe",
        "unit_name": worker_unit_name(GENERATION_ID, WORKER_UUID),
        "main_pid": 12345,
        "control_group": f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "pid": 12345,
        "returncode": None,
        "alive": True,
        "memory_source": "cgroup_memory_current",
    }


def test_worker_identity_accepts_a_complete_generation_bound_dto() -> None:
    identity = worker_identity(
        _dto(),
        generation_id=GENERATION_ID,
        supervisor_unit=SUPERVISOR_UNIT,
    )

    assert identity == (
        WORKER_UUID,
        12345,
        worker_unit_name(GENERATION_ID, WORKER_UUID),
        f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "cgroup_memory_current",
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("generation_id", "c" * 32, "autre génération"),
        ("supervisor_unit_name", "sensoriq-supervisor-other.service", "autre unité"),
        ("unit_name", "sensoriq-worker-wrong.service", "unité systemd inattendue"),
        ("main_pid", 54321, "MainPID"),
        ("control_group", "/user.slice/../outside", "ControlGroup"),
        ("alive", False, "worker vivant"),
        ("memory_source", "process_tree_rss", "source mémoire"),
    ],
)
def test_worker_identity_rejects_inconsistent_dto_fields(
    field: str,
    value: JsonValue,
    message: str,
) -> None:
    payload = _dto()
    payload[field] = value

    with pytest.raises(RuntimeError, match=message):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )


def test_worker_identity_rejects_malformed_worker_uuid() -> None:
    payload = _dto()
    payload["worker_uuid"] = "not-a-uuid"

    with pytest.raises(RuntimeError, match="UUID worker"):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )


def test_spawn_workers_concurrently_uses_independent_clients_and_one_start_barrier(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_multi_worker_probe_utils as probe_utils

    connect_lock = threading.Lock()
    connected_clients: list[object] = []
    fake_spawn_barrier = threading.Barrier(2)

    class FakeLauncher:
        def connect(self, generation_id: str, *, runtime_dir: Path) -> SimpleNamespace:
            assert generation_id == GENERATION_ID
            assert runtime_dir == tmp_path
            client = SimpleNamespace(
                generation_id=generation_id,
                unit_name=SUPERVISOR_UNIT,
                identity=SimpleNamespace(control_group="/user.slice/supervisor.service"),
            )
            with connect_lock:
                connected_clients.append(client)
            return client

    def fake_spawn_worker(
        handle: SimpleNamespace,
        *,
        label: str,
        launcher: FakeLauncher,
        workdir: Path,
        proc_root: Path,
        cgroup_root: Path,
        memory_max_bytes: int,
        register_unit: Callable[[str, str], None],
    ) -> WorkerProbe:
        fake_spawn_barrier.wait(timeout=5.0)
        worker_uuid = "c" * 32 if label.endswith("a") else "d" * 32
        unit_name = worker_unit_name(GENERATION_ID, worker_uuid)
        control_group = f"/user.slice/{unit_name}"
        register_unit(unit_name, control_group)
        return WorkerProbe(
            worker_uuid=worker_uuid,
            unit_name=unit_name,
            pid=12345 if worker_uuid.startswith("c") else 12346,
            start_time_ticks=100 if worker_uuid.startswith("c") else 101,
            control_group=control_group,
            memory_max_bytes=memory_max_bytes,
            memory_current_bytes=1024,
            memory_source="cgroup_memory_current",
            log_path=str(workdir / f"{worker_uuid}.log"),
        )

    monkeypatch.setattr(probe_utils, "spawn_worker", fake_spawn_worker)
    registered: dict[str, str] = {}
    register_lock = threading.Lock()

    def register_unit(unit_name: str, control_group: str) -> None:
        with register_lock:
            registered[unit_name] = control_group

    workers, timings = spawn_workers_concurrently(
        GENERATION_ID,
        supervisor_unit=SUPERVISOR_UNIT,
        labels=("concurrent-a", "concurrent-b"),
        launcher=FakeLauncher(),  # type: ignore[arg-type]
        runtime_directory=tmp_path,
        workdir=tmp_path,
        proc_root=tmp_path / "proc",
        cgroup_root=tmp_path / "cgroup",
        memory_max_bytes=536870912,
        register_unit=register_unit,
    )

    assert len(connected_clients) == 2
    assert connected_clients[0] is not connected_clients[1]
    assert {worker.worker_uuid for worker in workers} == {"c" * 32, "d" * 32}
    assert len({worker.control_group for worker in workers}) == 2
    assert set(registered) == {worker.unit_name for worker in workers}
    assert set(timings) == {"concurrent-a", "concurrent-b"}


def test_spawn_workers_concurrently_rejects_duplicate_labels() -> None:
    with pytest.raises(ValueError, match="doivent être uniques"):
        spawn_workers_concurrently(
            GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
            labels=("duplicate", "duplicate"),
            launcher=object(),  # type: ignore[arg-type]
            runtime_directory=Path("/unused"),
            workdir=Path("/unused"),
            proc_root=Path("/unused"),
            cgroup_root=Path("/unused"),
            memory_max_bytes=536870912,
            register_unit=lambda _unit, _group: None,
        )


def test_unloaded_unit_is_accepted_only_when_its_cgroup_directory_is_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    monkeypatch.setattr(
        runtime_probe,
        "_run",
        lambda arguments, **_kwargs: subprocess.CompletedProcess(
            arguments, 0, "LoadState=not-found\n", ""
        ),
    )
    control_group = "/user.slice/sensoriq-worker-test.service"
    assert unit_is_unloaded_and_cgroup_absent(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group=control_group,
        cgroup_root=tmp_path,
    )

    cgroup_directory = runtime_probe._cgroup_directory(tmp_path, control_group)
    cgroup_directory.mkdir(parents=True)
    assert not unit_is_unloaded_and_cgroup_absent(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group=control_group,
        cgroup_root=tmp_path,
    )


def test_cleanup_does_not_stop_an_already_unloaded_unit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    calls: list[list[str]] = []

    def fake_run(arguments: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(arguments))
        return subprocess.CompletedProcess(arguments, 0, "LoadState=not-found\n", "")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    stop_unit_and_wait(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        expected_control_group="/user.slice/sensoriq-worker-test.service",
        cgroup_root=tmp_path,
        stop_timeout=2.0,
        wait_timeout=2.0,
    )

    assert len(calls) == 1
    assert "--property=LoadState" in calls[0]
    assert "stop" not in calls[0]


def test_cleanup_fails_closed_when_unloaded_unit_still_has_a_cgroup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    calls: list[list[str]] = []

    def fake_run(arguments: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(arguments))
        if "--property=LoadState" in arguments:
            return subprocess.CompletedProcess(arguments, 0, "LoadState=not-found\n", "")
        return subprocess.CompletedProcess(arguments, 1, "", "Unit not loaded")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    control_group = "/user.slice/sensoriq-worker-test.service"
    runtime_probe._cgroup_directory(tmp_path, control_group).mkdir(parents=True)

    with pytest.raises(RuntimeError, match="Unit not loaded"):
        stop_unit_and_wait(
            systemctl="systemctl",
            unit_name="sensoriq-worker-test.service",
            expected_control_group=control_group,
            cgroup_root=tmp_path,
            stop_timeout=2.0,
            wait_timeout=2.0,
        )

    assert any("stop" in call for call in calls)


def test_wait_unit_terminated_accepts_unloaded_unit_when_cgroup_is_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    control_group = "/user.slice/sensoriq-worker-gone.service"
    monkeypatch.setattr(
        runtime_probe,
        "_unit_state",
        lambda *_args, **_kwargs: UnitState(
            "", "", 0, "", None, None, None, load_state="not-found"
        ),
    )
    monkeypatch.setattr(
        runtime_probe,
        "_run",
        lambda arguments, **_kwargs: subprocess.CompletedProcess(
            args=arguments,
            returncode=0,
            stdout="LoadState=not-found\n",
            stderr="",
        ),
    )

    state = wait_unit_terminated(
        systemctl="systemctl",
        unit_name="sensoriq-worker-gone.service",
        expected_control_group=control_group,
        cgroup_root=tmp_path,
        timeout=0.1,
    )

    assert state.load_state == "not-found"
    assert state.main_pid == 0


def test_wait_unit_terminated_rejects_unloaded_unit_with_existing_cgroup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    control_group = "/user.slice/sensoriq-worker-live.service"
    cgroup_directory = runtime_probe._cgroup_directory(tmp_path, control_group)
    cgroup_directory.mkdir(parents=True)
    (cgroup_directory / "cgroup.procs").write_text("123\n", encoding="ascii")

    monkeypatch.setattr(
        runtime_probe,
        "_unit_state",
        lambda *_args, **_kwargs: UnitState(
            "", "", 0, "", None, None, None, load_state="not-found"
        ),
    )

    with pytest.raises(TimeoutError, match="cgroup toujours présent"):
        wait_unit_terminated(
            systemctl="systemctl",
            unit_name="sensoriq-worker-live.service",
            expected_control_group=control_group,
            cgroup_root=tmp_path,
            timeout=0.01,
        )


def test_wait_unit_terminated_confirms_unload_after_lookup_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    def fail_lookup(*_args: object, **_kwargs: object) -> UnitState:
        raise RuntimeError("temporary systemd lookup failure")

    monkeypatch.setattr(runtime_probe, "_unit_state", fail_lookup)
    monkeypatch.setattr(
        runtime_probe,
        "_run",
        lambda arguments, **_kwargs: subprocess.CompletedProcess(
            args=arguments,
            returncode=0,
            stdout="LoadState=not-found\n",
            stderr="",
        ),
    )

    state = wait_unit_terminated(
        systemctl="systemctl",
        unit_name="sensoriq-worker-gone.service",
        expected_control_group="/user.slice/sensoriq-worker-gone.service",
        cgroup_root=tmp_path,
        timeout=0.1,
    )

    assert state.active_state == "inactive"
    assert state.sub_state == "dead"
    assert state.main_pid == 0


def test_worker_identity_rejects_bool_as_worker_pid() -> None:
    payload = _dto()
    payload["pid"] = True
    payload["main_pid"] = True

    with pytest.raises(RuntimeError, match="PID worker"):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )
