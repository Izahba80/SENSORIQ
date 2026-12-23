"""Deterministic tests for transient systemd worker creation and readiness."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

import pytest
from benchmarks.s2_executions.readiness import ReadinessMessage, encode_message
from benchmarks.s2_executions.readiness_transport import PeerCredentials, ReadinessFrame
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_controller import SystemdWorkerController
from benchmarks.s2_executions.systemd_lifecycle import SystemdCommandError

GENERATION_ID = "a" * 32
WORKER_UUID = "b" * 32
SUPERVISOR = supervisor_unit_name(GENERATION_ID)
WORKER = worker_unit_name(GENERATION_ID, WORKER_UUID)
SUPERVISOR_CGROUP = f"/user.slice/{SUPERVISOR}"
SUPERVISOR_MAIN_PID = 3210
SUPERVISOR_IDENTITY = SupervisorIdentity(
    generation_id=GENERATION_ID,
    unit_name=SUPERVISOR,
    main_pid=SUPERVISOR_MAIN_PID,
    control_group=SUPERVISOR_CGROUP,
    uid=1000,
    process_start_time_ticks=12345,
)
WORKER_CGROUP = f"/user.slice/{WORKER}"
MAIN_PID = 4321
MEMORY_LIMIT = 64 * 1024 * 1024
READINESS_INSTANCE = "attempt-controller-1"
READINESS_TOKEN = "controller-readiness-test-secret"  # noqa: S105


def supervisor_properties(
    *,
    active_state: str = "active",
    sub_state: str = "running",
    main_pid: int = SUPERVISOR_MAIN_PID,
    control_group: str = SUPERVISOR_CGROUP,
) -> str:
    return "\n".join(
        (
            f"MainPID={main_pid}",
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={control_group}",
        )
    )


def worker_properties(
    *,
    active_state: str = "active",
    sub_state: str = "running",
    main_pid: int = MAIN_PID,
    control_group: str = WORKER_CGROUP,
    kill_mode: str = "control-group",
    memory_max: int | str = MEMORY_LIMIT,
    memory_swap_max: int | str = 0,
    binds_to: str = SUPERVISOR,
    after: str = f"basic.target {SUPERVISOR}",
    result: str = "success",
    exit_status: int = 0,
    exec_code: int = 0,
) -> str:
    return "\n".join(
        (
            f"MainPID={main_pid}",
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={control_group}",
            f"KillMode={kill_mode}",
            f"MemoryMax={memory_max}",
            f"MemorySwapMax={memory_swap_max}",
            f"BindsTo={binds_to}",
            f"After={after}",
            f"Result={result}",
            f"ExecMainCode={exec_code}",
            f"ExecMainStatus={exit_status}",
        )
    )


def readiness_frame(
    *,
    peer_pid: int = MAIN_PID,
    message_pid: int = MAIN_PID,
    token: str = READINESS_TOKEN,
    generation_id: str = GENERATION_ID,
    worker_uuid: str = WORKER_UUID,
) -> ReadinessFrame:
    payload = encode_message(
        ReadinessMessage(
            generation_id=generation_id,
            worker_uuid=worker_uuid,
            instance_id=READINESS_INSTANCE,
            token=token,
            worker_pid=message_pid,
            worker_unit=worker_unit_name(generation_id, worker_uuid),
        )
    )
    return ReadinessFrame(
        payload,
        PeerCredentials(pid=peer_pid, uid=1000, gid=1000),
    )


class FakeReadinessServer:
    def __init__(self, frame: ReadinessFrame | None = None) -> None:
        self.frame = frame or readiness_frame()
        self.timeouts: list[float | None] = []
        self.receive_calls = 0

    def receive(self, *, timeout: float | None = None) -> ReadinessFrame:
        self.receive_calls += 1
        self.timeouts.append(timeout)
        return self.frame


class ReadinessKwargs(TypedDict):
    readiness_server: FakeReadinessServer
    generation_id: str
    worker_uuid: str
    expected_instance_id: str
    expected_token: str
    supervisor_identity: SupervisorIdentity
    working_directory: Path
    log_path: Path


def readiness_kwargs(
    server: FakeReadinessServer | None = None,
) -> ReadinessKwargs:
    return {
        "readiness_server": server or FakeReadinessServer(),
        "generation_id": GENERATION_ID,
        "worker_uuid": WORKER_UUID,
        "expected_instance_id": READINESS_INSTANCE,
        "expected_token": READINESS_TOKEN,
        "supervisor_identity": SUPERVISOR_IDENTITY,
        "working_directory": Path("/workspace/SENSORIQ"),
        "log_path": Path("/tmp/sensoriq-worker.log"),
    }


class FakeRunner:
    def __init__(
        self,
        *,
        supervisor_output: str | None = None,
        worker_outputs: list[str] | None = None,
        systemd_run_returncode: int = 0,
        systemd_run_timeout: bool = False,
        systemctl_stop_returncode: int = 0,
        worker_load_states: list[str] | None = None,
        clear_cgroup_on_stop: bool = False,
    ) -> None:
        self.supervisor_output = supervisor_output or supervisor_properties()
        self.worker_outputs = list(worker_outputs or [worker_properties()])
        self.systemd_run_returncode = systemd_run_returncode
        self.systemd_run_timeout = systemd_run_timeout
        self.systemctl_stop_returncode = systemctl_stop_returncode
        self.worker_load_states = list(worker_load_states or ["loaded"])
        self.clear_cgroup_on_stop = clear_cgroup_on_stop
        self.cgroup_procs_path: Path | None = None
        self.stopped = False
        self.calls: list[list[str]] = []
        self.timeouts: list[float] = []

    def run(
        self,
        args: Sequence[str],
        *,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        command = list(args)
        self.calls.append(command)
        self.timeouts.append(timeout)
        if command[0] == "systemd-run":
            if self.systemd_run_timeout:
                raise subprocess.TimeoutExpired(command, timeout)
            return subprocess.CompletedProcess(
                command,
                self.systemd_run_returncode,
                "",
                "systemd-run rejected unit" if self.systemd_run_returncode else "",
            )
        if command[2] == "stop":
            if self.systemctl_stop_returncode:
                return subprocess.CompletedProcess(
                    command, self.systemctl_stop_returncode, "", "stop failed"
                )
            self.stopped = True
            if self.clear_cgroup_on_stop and self.cgroup_procs_path is not None:
                self.cgroup_procs_path.write_text("", encoding="ascii")
            return subprocess.CompletedProcess(command, 0, "", "")
        unit_name = command[3]
        if unit_name == SUPERVISOR:
            return subprocess.CompletedProcess(command, 0, self.supervisor_output, "")
        if unit_name == WORKER:
            if "--property=LoadState" in command:
                load_state = (
                    self.worker_load_states.pop(0)
                    if len(self.worker_load_states) > 1
                    else self.worker_load_states[0]
                )
                active_state = "inactive" if self.stopped else "active"
                output = (
                    f"LoadState={load_state}\n"
                    f"ActiveState={active_state}\n"
                    f"ControlGroup={WORKER_CGROUP}"
                )
                return subprocess.CompletedProcess(command, 0, output, "")
            if self.stopped:
                output = worker_properties(
                    active_state="inactive",
                    sub_state="dead",
                    main_pid=0,
                    control_group="",
                )
            elif len(self.worker_outputs) > 1:
                output = self.worker_outputs.pop(0)
            else:
                output = self.worker_outputs[0]
            return subprocess.CompletedProcess(command, 0, output, "")
        raise AssertionError(f"unexpected unit: {unit_name}")


def prepare_cgroup(
    tmp_path: Path,
    *,
    main_pid: int = MAIN_PID,
    populated: int = 0,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "memory.max").write_text(str(MEMORY_LIMIT), encoding="ascii")
    (cgroup_dir / "memory.swap.max").write_text("0", encoding="ascii")
    (cgroup_dir / "cgroup.procs").write_text(f"{main_pid}\n", encoding="ascii")
    (cgroup_dir / "cgroup.events").write_text(
        f"populated {populated}\nfrozen 0\n", encoding="ascii"
    )
    proc_dir = tmp_path / "proc" / str(main_pid)
    proc_dir.mkdir(parents=True)
    (proc_dir / "cgroup").write_text(f"0::{WORKER_CGROUP}\n", encoding="utf-8")


def make_controller(
    tmp_path: Path,
    runner: FakeRunner,
    **kwargs: object,
) -> SystemdWorkerController:
    runner.cgroup_procs_path = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/") / "cgroup.procs"
    return SystemdWorkerController(
        runner=runner,
        cgroup_root=tmp_path / "cgroup",
        proc_root=tmp_path / "proc",
        sleep=lambda _: None,
        **kwargs,
    )


def test_controller_starts_worker_and_returns_verified_lifecycle(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    lifecycle = controller.start_worker(
        unit_name=WORKER,
        supervisor_unit=SUPERVISOR,
        command=("python", "-m", "benchmarks.s2_executions.worker"),
        memory_max_bytes=MEMORY_LIMIT,
        **readiness_kwargs(),
    )

    assert lifecycle.pid == MAIN_PID
    start_call = next(call for call in runner.calls if call[0] == "systemd-run")
    assert start_call[:2] == ["systemd-run", "--user"]
    assert "--no-block" in start_call
    assert "--property=Type=exec" in start_call
    assert "--property=Restart=no" in start_call
    assert "--property=KillMode=control-group" in start_call
    assert f"--property=MemoryMax={MEMORY_LIMIT}" in start_call
    assert "--property=MemorySwapMax=0" in start_call
    assert "--property=WorkingDirectory=/workspace/SENSORIQ" in start_call
    assert "--property=StandardOutput=append:/tmp/sensoriq-worker.log" in start_call
    assert "--property=StandardError=append:/tmp/sensoriq-worker.log" in start_call
    assert f"--property=BindsTo={SUPERVISOR}" in start_call
    assert f"--property=After={SUPERVISOR}" in start_call
    assert start_call[-4:] == [
        "--",
        "python",
        "-m",
        "benchmarks.s2_executions.worker",
    ]


def test_controller_stops_unit_when_worker_properties_are_unsafe(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(worker_outputs=[worker_properties(kill_mode="process")])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="KillMode"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert [call[2] for call in runner.calls if call[0] == "systemctl"][-1] == "show"
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_worker_when_swap_limit_is_not_zero(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(worker_outputs=[worker_properties(memory_swap_max=MEMORY_LIMIT)])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match=r"memory.swap.max"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_main_pid_outside_worker_cgroup(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, main_pid=9999)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="MainPID absent"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_inactive_supervisor_before_starting_worker(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(
        supervisor_output=supervisor_properties(active_state="inactive", sub_state="dead")
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="superviseur non active"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert not any(call[0] == "systemd-run" for call in runner.calls)


def test_controller_does_not_cleanup_when_systemd_run_rejects_creation(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(systemd_run_returncode=1)
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="systemd-run rejected"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert not any(call[2] == "stop" for call in runner.calls if call[0] == "systemctl")


@pytest.mark.parametrize("unit_name", ["-unsafe.service", "../worker.service", "bad name.service"])
def test_controller_rejects_unsafe_unit_names_before_system_calls(
    tmp_path: Path,
    unit_name: str,
) -> None:
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(ValueError, match="nom d'unité"):
        controller.start_worker(
            unit_name=unit_name,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert runner.calls == []


def test_controller_failed_start_cleanup_rejects_populated_cgroup(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="contient encore 1 processus"):
        controller._cleanup_failed_start(WORKER, expected_control_group=WORKER_CGROUP)


def test_controller_failed_start_cleanup_accepts_destroyed_cgroup(
    tmp_path: Path,
) -> None:
    import shutil

    prepare_cgroup(tmp_path)
    shutil.rmtree(tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/"))
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    controller._cleanup_failed_start(WORKER, expected_control_group=WORKER_CGROUP)


def test_controller_failed_start_cleanup_rejects_missing_procs_file(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match=r"cgroup\.procs absent"):
        controller._cleanup_failed_start(WORKER, expected_control_group=WORKER_CGROUP)


def test_controller_authenticates_readiness_before_returning_handle(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)
    readiness_server = FakeReadinessServer()

    lifecycle = controller.start_worker(
        unit_name=WORKER,
        supervisor_unit=SUPERVISOR,
        command=("python", "-m", "benchmarks.s2_executions.worker"),
        memory_max_bytes=MEMORY_LIMIT,
        supervisor_identity=SUPERVISOR_IDENTITY,
        working_directory=Path("/workspace/SENSORIQ"),
        log_path=Path("/tmp/sensoriq-worker.log"),
        readiness_server=readiness_server,
        generation_id=GENERATION_ID,
        worker_uuid=WORKER_UUID,
        expected_instance_id=READINESS_INSTANCE,
        expected_token=READINESS_TOKEN,
    )

    assert lifecycle.pid == MAIN_PID
    assert readiness_server.receive_calls == 1
    received_timeout = readiness_server.timeouts[0]
    assert received_timeout is not None
    assert 0 < received_timeout <= 15


def test_controller_rejects_invalid_readiness_and_stops_unpublished_worker(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)
    wrong_token = f"{READINESS_TOKEN}-wrong"
    readiness_server = FakeReadinessServer(readiness_frame(token=wrong_token))

    with pytest.raises(SystemdCommandError, match="jeton readiness invalide"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "benchmarks.s2_executions.worker"),
            memory_max_bytes=MEMORY_LIMIT,
            supervisor_identity=SUPERVISOR_IDENTITY,
            working_directory=Path("/workspace/SENSORIQ"),
            log_path=Path("/tmp/sensoriq-worker.log"),
            readiness_server=readiness_server,
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            expected_instance_id=READINESS_INSTANCE,
            expected_token=READINESS_TOKEN,
        )

    assert readiness_server.receive_calls == 1
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


@pytest.mark.parametrize(
    ("peer_pid", "message_pid"),
    [(MAIN_PID + 1, MAIN_PID + 1), (MAIN_PID, MAIN_PID + 1)],
)
def test_controller_rejects_readiness_peer_or_declared_pid_mismatch(
    tmp_path: Path,
    peer_pid: int,
    message_pid: int,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)
    readiness_server = FakeReadinessServer(
        readiness_frame(peer_pid=peer_pid, message_pid=message_pid)
    )

    with pytest.raises(SystemdCommandError):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "benchmarks.s2_executions.worker"),
            memory_max_bytes=MEMORY_LIMIT,
            supervisor_identity=SUPERVISOR_IDENTITY,
            working_directory=Path("/workspace/SENSORIQ"),
            log_path=Path("/tmp/sensoriq-worker.log"),
            readiness_server=readiness_server,
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            expected_instance_id=READINESS_INSTANCE,
            expected_token=READINESS_TOKEN,
        )

    assert readiness_server.receive_calls == 1
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_readiness_from_another_generation_and_cleans_up(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)
    foreign_frame = readiness_frame(generation_id="c" * 32, worker_uuid="d" * 32)

    with pytest.raises(SystemdCommandError, match="génération readiness inattendue"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            supervisor_identity=SUPERVISOR_IDENTITY,
            working_directory=Path("/workspace/SENSORIQ"),
            log_path=Path("/tmp/sensoriq-worker.log"),
            readiness_server=FakeReadinessServer(foreign_frame),
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            expected_instance_id=READINESS_INSTANCE,
            expected_token=READINESS_TOKEN,
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_supervisor_unit_not_bound_to_generation_before_system_calls(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(ValueError, match="unité superviseur ne correspond pas"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit="sensoriq-supervisor-other.service",
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            supervisor_identity=SUPERVISOR_IDENTITY,
            working_directory=Path("/workspace/SENSORIQ"),
            log_path=Path("/tmp/sensoriq-worker.log"),
            readiness_server=FakeReadinessServer(),
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            expected_instance_id=READINESS_INSTANCE,
            expected_token=READINESS_TOKEN,
        )

    assert runner.calls == []


def test_controller_rejects_empty_readiness_expectation_before_start(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(ValueError, match="instance_id readiness invalide"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            supervisor_identity=SUPERVISOR_IDENTITY,
            working_directory=Path("/workspace/SENSORIQ"),
            log_path=Path("/tmp/sensoriq-worker.log"),
            readiness_server=FakeReadinessServer(),
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            expected_instance_id="",
            expected_token=READINESS_TOKEN,
        )

    assert runner.calls == []


def test_controller_cleans_up_when_systemd_run_times_out_after_unit_creation(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(systemd_run_timeout=True, clear_cgroup_on_stop=True)
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="arrêt et nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls
    assert any(call[0] == "systemctl" and "--property=LoadState" in call for call in runner.calls)


def test_controller_waits_for_delayed_unit_before_timeout_cleanup(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(
        systemd_run_timeout=True,
        worker_load_states=["not-found", "loaded"],
        clear_cgroup_on_stop=True,
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="arrêt et nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    load_state_checks = [
        call
        for call in runner.calls
        if call[0] == "systemctl" and call[2] == "show" and "--property=LoadState" in call
    ]
    assert len(load_state_checks) == 2
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_fails_closed_if_timed_out_unit_never_appears(
    tmp_path: Path,
) -> None:
    runner = FakeRunner(
        systemd_run_timeout=True,
        worker_load_states=["not-found"],
    )
    controller = make_controller(tmp_path, runner, cleanup_timeout=0.01)

    with pytest.raises(SystemdCommandError, match="attendant l'apparition"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert not any(call[0] == "systemctl" and call[2] == "stop" for call in runner.calls)


def test_controller_fails_closed_when_timeout_cleanup_cannot_stop_active_unit(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(
        systemd_run_timeout=True,
        systemctl_stop_returncode=1,
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="échec du nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_uses_one_deadline_for_timeout_cleanup(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(systemd_run_timeout=True, clear_cgroup_on_stop=True)
    controller = make_controller(
        tmp_path,
        runner,
        command_timeout=5.0,
        cleanup_timeout=2.0,
    )

    with pytest.raises(SystemdCommandError, match="arrêt et nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    cleanup_calls = [
        (call, timeout)
        for call, timeout in zip(runner.calls, runner.timeouts, strict=True)
        if call[0] == "systemctl"
        and (call[2] == "stop" or (call[2] == "show" and call[3] == WORKER))
    ]
    assert [call[2] for call, _ in cleanup_calls] == ["show", "stop", "show"]
    assert all(timeout <= 2.0 for _, timeout in cleanup_calls)


def test_controller_rejects_supervisor_main_pid_that_differs_from_captured_identity(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(
        supervisor_output=supervisor_properties(main_pid=SUPERVISOR_MAIN_PID + 1)
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="MainPID du superviseur"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert not any(call[0] == "systemd-run" for call in runner.calls)


def test_controller_rejects_supervisor_main_pid_that_differs_from_captured_identity(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(
        supervisor_output=supervisor_properties(main_pid=SUPERVISOR_MAIN_PID + 1)
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="MainPID du superviseur"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert not any(call[0] == "systemd-run" for call in runner.calls)
