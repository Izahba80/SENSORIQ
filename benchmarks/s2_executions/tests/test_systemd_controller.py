"""Deterministic tests for transient systemd worker creation and readiness."""

# ruff: noqa: S101

from __future__ import annotations

import os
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
TEST_WORKING_DIRECTORY = Path.cwd().resolve()
TEST_LOG_PATH = TEST_WORKING_DIRECTORY / ".worker.log"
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
    service_type: str = "exec",
    working_directory: Path = TEST_WORKING_DIRECTORY,
    standard_output: str | None = None,
    standard_error: str | None = None,
) -> str:
    output_path = "append" if standard_output is None else standard_output
    error_path = "append" if standard_error is None else standard_error
    return "\n".join(
        (
            f"MainPID={main_pid}",
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={control_group}",
            f"Type={service_type}",
            f"WorkingDirectory={working_directory}",
            f"StandardOutput={output_path}",
            f"StandardError={error_path}",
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
    *,
    log_path: Path = TEST_LOG_PATH,
) -> ReadinessKwargs:
    return {
        "readiness_server": server or FakeReadinessServer(),
        "generation_id": GENERATION_ID,
        "worker_uuid": WORKER_UUID,
        "expected_instance_id": READINESS_INSTANCE,
        "expected_token": READINESS_TOKEN,
        "supervisor_identity": SUPERVISOR_IDENTITY,
        "working_directory": TEST_WORKING_DIRECTORY,
        "log_path": log_path,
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
                requested_properties = [
                    argument for argument in command if argument.startswith("--property=")
                ]
                if len(requested_properties) == 1:
                    output = f"LoadState={load_state}"
                elif self.stopped:
                    snapshot = worker_properties(
                        active_state="inactive",
                        sub_state="dead",
                        main_pid=0,
                        control_group="",
                    )
                    output = f"LoadState={load_state}\n{snapshot}"
                elif len(self.worker_outputs) > 1:
                    output = f"LoadState={load_state}\n{self.worker_outputs.pop(0)}"
                else:
                    output = f"LoadState={load_state}\n{self.worker_outputs[0]}"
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


def prepare_worker_stdio(
    tmp_path: Path,
    log_path: Path,
    *,
    wrong_fd: int | None = None,
    append_fds: frozenset[int] = frozenset({1, 2}),
) -> None:
    """Create deterministic /proc fd/fdinfo fixtures for the worker log."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.touch(mode=0o600)
    if os.name == "posix":
        log_path.chmod(0o600)

    proc_directory = tmp_path / "proc" / str(MAIN_PID)
    fd_directory = proc_directory / "fd"
    fdinfo_directory = proc_directory / "fdinfo"
    fd_directory.mkdir(parents=True)
    fdinfo_directory.mkdir(parents=True)

    for descriptor in (1, 2):
        target = log_path
        if descriptor == wrong_fd:
            target = tmp_path / f"unexpected-{descriptor}.log"
            target.touch(mode=0o600)
        os.link(target, fd_directory / str(descriptor))
        flags = 0o102001 if descriptor in append_fds else 0o100001
        (fdinfo_directory / str(descriptor)).write_text(
            f"pos:\t0\nflags:\t{flags:o}\n",
            encoding="ascii",
        )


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
    log_path = tmp_path / "worker.log"
    prepare_worker_stdio(tmp_path, log_path)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    lifecycle = controller.start_worker(
        unit_name=WORKER,
        supervisor_unit=SUPERVISOR,
        command=("python", "-m", "benchmarks.s2_executions.worker"),
        memory_max_bytes=MEMORY_LIMIT,
        **readiness_kwargs(log_path=log_path),
    )

    assert lifecycle.pid == MAIN_PID
    start_call = next(call for call in runner.calls if call[0] == "systemd-run")
    assert start_call[:2] == ["systemd-run", "--user"]
    assert "--no-block" in start_call
    assert "--property=Type=exec" in start_call
    assert "--property=Restart=no" in start_call
    assert "--property=KillMode=control-group" in start_call
    # systemd 255.4 rejects JobTimeoutSec for transient units; controller
    # cleanup is bounded internally while both startup timeouts remain set.
    assert not any(arg.startswith("--property=JobTimeoutSec=") for arg in start_call)
    assert any(arg.startswith("--property=JobRunningTimeoutSec=") for arg in start_call)
    assert any(arg.startswith("--property=TimeoutStartSec=") for arg in start_call)
    assert f"--property=MemoryMax={MEMORY_LIMIT}" in start_call
    assert "--property=MemorySwapMax=0" in start_call
    assert f"--property=WorkingDirectory={TEST_WORKING_DIRECTORY}" in start_call
    assert f"--property=StandardOutput=append:{log_path}" in start_call
    assert f"--property=StandardError=append:{log_path}" in start_call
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


@pytest.mark.parametrize(
    ("wrong_fd", "append_fds", "message"),
    [
        (1, frozenset({1, 2}), "fd 1 du worker ne pointe pas vers le journal attendu"),
        (None, frozenset({1}), "fd 2 du worker n'est pas ouvert en append"),
    ],
)
def test_controller_rejects_worker_with_unverified_log_descriptors(
    tmp_path: Path,
    wrong_fd: int | None,
    append_fds: frozenset[int],
    message: str,
) -> None:
    prepare_cgroup(tmp_path)
    log_path = tmp_path / "worker.log"
    prepare_worker_stdio(
        tmp_path,
        log_path,
        wrong_fd=wrong_fd,
        append_fds=append_fds,
    )
    runner = FakeRunner(clear_cgroup_on_stop=True)
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match=message):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "benchmarks.s2_executions.worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(log_path=log_path),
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


@pytest.mark.parametrize(
    ("properties", "message"),
    [
        (worker_properties(service_type="simple"), "Type"),
        (worker_properties(working_directory=Path.cwd().resolve().parent), "WorkingDirectory"),
        (worker_properties(standard_output="inherit"), "StandardOutput"),
        (worker_properties(standard_error="inherit"), "StandardError"),
    ],
)
def test_controller_rejects_worker_service_io_properties_that_do_not_match_request(
    tmp_path: Path,
    properties: str,
    message: str,
) -> None:
    prepare_cgroup(tmp_path)
    runner = FakeRunner(worker_outputs=[properties])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match=message):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "benchmarks.s2_executions.worker"),
            memory_max_bytes=MEMORY_LIMIT,
            **readiness_kwargs(),
        )

    assert any(call[0] == "systemctl" and "--user" in call for call in runner.calls)
    assert any(call[0] == "systemctl" and call[2] == "stop" for call in runner.calls)
