"""Deterministic tests for transient systemd worker creation and readiness."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from benchmarks.s2_executions.systemd_controller import SystemdWorkerController
from benchmarks.s2_executions.systemd_lifecycle import SystemdCommandError

SUPERVISOR = "sensoriq-supervisor-g1.service"
WORKER = "sensoriq-worker-g1-a1.service"
SUPERVISOR_CGROUP = "/user.slice/sensoriq-supervisor-g1.service"
WORKER_CGROUP = "/user.slice/sensoriq-worker-g1-a1.service"
MAIN_PID = 4321
MEMORY_LIMIT = 64 * 1024 * 1024


def supervisor_properties(
    *,
    active_state: str = "active",
    sub_state: str = "running",
) -> str:
    return "\n".join(
        (
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={SUPERVISOR_CGROUP}",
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
            "ExecMainCode=1",
            f"ExecMainStatus={exit_status}",
        )
    )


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
    ) -> None:
        self.supervisor_output = supervisor_output or supervisor_properties()
        self.worker_outputs = list(worker_outputs or [worker_properties()])
        self.systemd_run_returncode = systemd_run_returncode
        self.systemd_run_timeout = systemd_run_timeout
        self.systemctl_stop_returncode = systemctl_stop_returncode
        self.worker_load_states = list(worker_load_states or ["loaded"])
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
            self.stopped = self.systemctl_stop_returncode == 0
            return subprocess.CompletedProcess(
                command,
                self.systemctl_stop_returncode,
                "",
                "systemctl stop failed" if self.systemctl_stop_returncode else "",
            )
        unit_name = command[3]
        if unit_name == SUPERVISOR:
            return subprocess.CompletedProcess(command, 0, self.supervisor_output, "")
        if unit_name == WORKER:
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
            if any(argument == "--property=LoadState" for argument in command):
                load_state = (
                    self.worker_load_states.pop(0)
                    if len(self.worker_load_states) > 1
                    else self.worker_load_states[0]
                )
                output = f"LoadState={load_state}\n{output}"
            return subprocess.CompletedProcess(command, 0, output, "")
        raise AssertionError(f"unexpected unit: {unit_name}")


def prepare_supervisor_process(
    tmp_path: Path,
    *,
    pid: int = 1234,
    cgroup: str = SUPERVISOR_CGROUP,
) -> None:
    proc_dir = tmp_path / "proc" / str(pid)
    proc_dir.mkdir(parents=True, exist_ok=True)
    (proc_dir / "cgroup").write_text(f"0::{cgroup}\\n", encoding="utf-8")


def prepare_cgroup(
    tmp_path: Path,
    *,
    main_pid: int = MAIN_PID,
    populated: int = 1,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "memory.max").write_text(str(MEMORY_LIMIT), encoding="ascii")
    (cgroup_dir / "memory.swap.max").write_text("0", encoding="ascii")
    process_list = f"{main_pid}\n" if populated else ""
    (cgroup_dir / "cgroup.procs").write_text(process_list, encoding="ascii")
    (cgroup_dir / "cgroup.events").write_text(
        f"populated {populated}\nfrozen 0\n",
        encoding="ascii",
    )
    proc_dir = tmp_path / "proc" / str(main_pid)
    proc_dir.mkdir(parents=True)
    (proc_dir / "cgroup").write_text(f"0::{WORKER_CGROUP}\n", encoding="utf-8")


def make_controller(
    tmp_path: Path,
    runner: FakeRunner,
    *,
    command_timeout: float = 5.0,
    cleanup_timeout: float = 10.0,
) -> SystemdWorkerController:
    return SystemdWorkerController(
        runner=runner,
        cgroup_root=tmp_path / "cgroup",
        proc_root=tmp_path / "proc",
        command_timeout=command_timeout,
        cleanup_timeout=cleanup_timeout,
        sleep=lambda _: None,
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
    )

    assert lifecycle.pid == MAIN_PID
    start_call = next(call for call in runner.calls if call[0] == "systemd-run")
    assert start_call[:2] == ["systemd-run", "--user"]
    assert "--no-block" in start_call
    assert "--property=Type=exec" in start_call
    assert "--property=Restart=no" in start_call
    assert "--property=KillMode=control-group" in start_call
    assert "--property=JobTimeoutSec=10.0s" in start_call
    assert "--property=JobRunningTimeoutSec=15.0s" in start_call
    assert "--property=TimeoutStartSec=15.0s" in start_call
    assert f"--property=MemoryMax={MEMORY_LIMIT}" in start_call
    assert "--property=MemorySwapMax=0" in start_call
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
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(worker_outputs=[worker_properties(kill_mode="process")])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="KillMode"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    assert [call[2] for call in runner.calls if call[0] == "systemctl"][-1] == "show"
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_worker_when_swap_limit_is_not_zero(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(worker_outputs=[worker_properties(memory_swap_max=MEMORY_LIMIT)])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match=r"memory.swap.max"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_rejects_main_pid_outside_worker_cgroup(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, main_pid=9999, populated=0)
    runner = FakeRunner()
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="MainPID absent"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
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
        )

    assert not any(call[0] == "systemd-run" for call in runner.calls)


def test_controller_cleans_up_when_systemd_run_times_out_ambiguously(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(systemd_run_timeout=True)
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="arrêt et nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls
    assert [
        "systemctl",
        "--user",
        "show",
        WORKER,
        "--no-pager",
        "--property=LoadState",
        "--property=ActiveState",
        "--property=ControlGroup",
    ] in runner.calls


def test_controller_waits_for_delayed_unit_before_cleanup_after_run_timeout(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(
        systemd_run_timeout=True,
        worker_load_states=["not-found", "loaded"],
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="arrêt et nettoyage"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    load_checks = [
        call
        for call in runner.calls
        if call[0] == "systemctl" and call[2] == "show" and "--property=LoadState" in call
    ]
    assert len(load_checks) == 2
    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_fails_closed_when_worker_cgroup_remains_populated(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path)
    cgroup_events = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/") / "cgroup.events"
    cgroup_events.write_text("populated 1\nfrozen 0\n", encoding="ascii")
    runner = FakeRunner(
        worker_outputs=[worker_properties(kill_mode="process")],
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="encore peuplé"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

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
        )

    assert not any(call[0] == "systemctl" and call[2] == "stop" for call in runner.calls)


def test_controller_fails_closed_when_timeout_cleanup_cannot_stop_active_unit(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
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
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls
    assert [
        "systemctl",
        "--user",
        "show",
        WORKER,
        "--no-pager",
        "--property=LoadState",
        "--property=ActiveState",
        "--property=ControlGroup",
    ] in runner.calls


def test_controller_uses_one_deadline_for_stop_and_terminal_verification(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(systemd_run_timeout=True)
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
        )

    cleanup_calls = [
        (call, timeout)
        for call, timeout in zip(runner.calls, runner.timeouts, strict=True)
        if call[0] == "systemctl"
        and (call[2] == "stop" or (call[2] == "show" and call[3] == WORKER))
    ]
    assert [call[2] for call, _ in cleanup_calls] == ["show", "stop", "show"]
    assert all(timeout <= 2.0 for _, timeout in cleanup_calls)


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
        )

    assert runner.calls == []


@pytest.mark.parametrize(
    ("active_state", "sub_state"),
    [("active", "start"), ("active", "exited"), ("active", "dead")],
)
def test_controller_rejects_inconsistent_supervisor_substate(
    tmp_path: Path,
    active_state: str,
    sub_state: str,
) -> None:
    runner = FakeRunner(
        supervisor_output=supervisor_properties(
            active_state=active_state,
            sub_state=sub_state,
        )
    )
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="superviseur non active"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    assert not any(call[0] == "systemd-run" for call in runner.calls)


def test_controller_rejects_active_worker_with_non_running_substate(
    tmp_path: Path,
) -> None:
    prepare_cgroup(tmp_path, populated=0)
    runner = FakeRunner(worker_outputs=[worker_properties(sub_state="start")])
    controller = make_controller(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="unité non active"):
        controller.start_worker(
            unit_name=WORKER,
            supervisor_unit=SUPERVISOR,
            command=("python", "-m", "worker"),
            memory_max_bytes=MEMORY_LIMIT,
        )

    assert ["systemctl", "--user", "stop", WORKER] in runner.calls


def test_controller_fails_closed_when_cgroup_events_is_missing(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    controller = make_controller(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.events absent"):
        controller._verify_cgroup_empty(WORKER_CGROUP)


def test_controller_fails_closed_when_cgroup_events_is_malformed(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / WORKER_CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.events").write_text(
        "populated 0\npopulated 0\n",
        encoding="ascii",
    )
    controller = make_controller(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.events invalide"):
        controller._verify_cgroup_empty(WORKER_CGROUP)



def test_controller_verifies_supervisor_process_cgroup_identity(tmp_path: Path) -> None:
    prepare_supervisor_process(tmp_path)
    controller = make_controller(tmp_path, FakeRunner())

    assert controller.verify_supervisor_process(SUPERVISOR, pid=1234) == SUPERVISOR_CGROUP


def test_controller_rejects_process_outside_declared_supervisor_unit(tmp_path: Path) -> None:
    prepare_supervisor_process(tmp_path, cgroup="/user.slice/other.service")
    controller = make_controller(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match="hors de l'unité déclarée"):
        controller.verify_supervisor_process(SUPERVISOR, pid=1234)


@pytest.mark.parametrize("contents", ["", "1:name=systemd:/user.slice/example", "0::/a\\n0::/b\\n"])
def test_controller_rejects_missing_or_ambiguous_supervisor_cgroup(
    tmp_path: Path,
    contents: str,
) -> None:
    proc_dir = tmp_path / "proc" / "1234"
    proc_dir.mkdir(parents=True)
    (proc_dir / "cgroup").write_text(contents, encoding="utf-8")
    controller = make_controller(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match="entrée cgroup v2 absente ou ambiguë"):
        controller.verify_supervisor_process(SUPERVISOR, pid=1234)


def test_controller_rejects_invalid_supervisor_pid(tmp_path: Path) -> None:
    controller = make_controller(tmp_path, FakeRunner())

    with pytest.raises(ValueError, match="PID superviseur invalide"):
        controller.verify_supervisor_process(SUPERVISOR, pid=0)
