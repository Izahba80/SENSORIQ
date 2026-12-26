"""Tests for the isolated systemd service lifecycle adapter."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from benchmarks.s2_executions.lifecycle import (
    ContainmentNotEmptyError,
    WorkerExitStatusUnavailableError,
)
from benchmarks.s2_executions.systemd_lifecycle import (
    SystemdCommandError,
    SystemdExitStatusUnavailableError,
    SystemdServiceWorkerLifecycle,
)

SUPERVISOR = "sensoriq-supervisor-g1.service"
WORKER = "sensoriq-worker-g1-a1.service"
CGROUP = "/user.slice/user-1000.slice/sensoriq-worker-g1.service"


def properties(
    *,
    main_pid: str = "4123",
    active_state: str = "active",
    sub_state: str = "running",
    exec_code: str | None = None,
    exec_status: str = "0",
) -> str:
    if exec_code is None:
        exec_code = "1" if active_state in {"inactive", "failed"} else "0"
    return "\n".join(
        (
            "LoadState=loaded",
            f"MainPID={main_pid}",
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={CGROUP}",
            "KillMode=control-group",
            "MemoryMax=67108864",
            "MemorySwapMax=0",
            f"BindsTo={SUPERVISOR}",
            f"After=basic.target {SUPERVISOR}",
            "Result=success",
            f"ExecMainCode={exec_code}",
            f"ExecMainStatus={exec_status}",
        )
    )


class FakeRunner:
    def __init__(self, outputs: list[str] | None = None) -> None:
        self.outputs = list(outputs or [properties()])
        self.calls: list[list[str]] = []

    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        if args[2] == "stop":
            return subprocess.CompletedProcess(args, 0, "", "")
        output = self.outputs.pop(0) if len(self.outputs) > 1 else self.outputs[0]
        return subprocess.CompletedProcess(args, 0, output, "")


def make_lifecycle(
    tmp_path: Path,
    runner: FakeRunner,
    *,
    command_timeout: float = 5.0,
) -> SystemdServiceWorkerLifecycle:
    return SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=runner,
        cgroup_root=tmp_path / "cgroup",
        proc_root=tmp_path / "proc",
        command_timeout=command_timeout,
        sleep=lambda _: None,
    )


def test_systemd_lifecycle_reads_worker_identity_and_state(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.pid == 4123
    assert lifecycle.alive()
    assert lifecycle.returncode is None


def test_systemd_lifecycle_waits_for_terminal_unit_state(tmp_path: Path) -> None:
    runner = FakeRunner(
        [
            properties(active_state="active"),
            properties(
                active_state="inactive",
                sub_state="dead",
                exec_code="1",
                exec_status="7",
            ).replace(f"ControlGroup={CGROUP}", "ControlGroup="),
        ]
    )
    lifecycle = make_lifecycle(tmp_path, runner)

    assert lifecycle.wait(timeout=1) == 7
    assert len(runner.calls) == 2


def test_systemd_lifecycle_uses_systemctl_stop_without_shell(tmp_path: Path) -> None:
    runner = FakeRunner()
    lifecycle = make_lifecycle(tmp_path, runner)

    lifecycle.terminate()

    assert runner.calls == [["systemctl", "--user", "stop", WORKER]]


def test_systemd_lifecycle_reads_cgroup_processes_and_memory(tmp_path: Path) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("4123\n4124\n", encoding="ascii")
    (cgroup_dir / "memory.current").write_text(str(3 * 1024 * 1024), encoding="ascii")
    proc_dir = tmp_path / "proc" / "4123"
    proc_dir.mkdir(parents=True)
    (proc_dir / "cgroup").write_text(f"0::{CGROUP}\n", encoding="utf-8")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.contains(4123)
    assert not lifecycle.contains(9999)
    assert lifecycle.active_processes() == 2
    assert lifecycle.memory_usage_mb() == 3.0


def test_systemd_lifecycle_rejects_malformed_properties(tmp_path: Path) -> None:
    runner = FakeRunner(["MainPID=1"])
    lifecycle = make_lifecycle(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="propriétés invalides"):
        lifecycle.alive()


def test_systemd_lifecycle_rejects_unsafe_unit_and_cgroup_names(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unit_name"):
        SystemdServiceWorkerLifecycle(
            "../worker.service",
            CGROUP,
            expected_supervisor_unit=SUPERVISOR,
            expected_memory_max_bytes=67108864,
        )
    with pytest.raises(ValueError, match="control_group"):
        SystemdServiceWorkerLifecycle(
            WORKER,
            "/safe/../escape",
            expected_supervisor_unit=SUPERVISOR,
            expected_memory_max_bytes=67108864,
        )


@pytest.mark.parametrize(
    ("property_name", "property_value", "expected_fragment"),
    [
        ("ControlGroup", "/different/cgroup", "ControlGroup"),
        ("KillMode", "process", "KillMode"),
        ("MemoryMax", "infinity", "MemoryMax"),
        ("MemorySwapMax", "67108864", "MemorySwapMax"),
        ("BindsTo", "other.service", "BindsTo"),
        ("After", "basic.target", "After"),
    ],
)
def test_active_worker_rejects_unsafe_systemd_properties(
    tmp_path: Path,
    property_name: str,
    property_value: str,
    expected_fragment: str,
) -> None:
    lines = properties().splitlines()
    output = "\n".join(
        (f"{property_name}={property_value}" if line.startswith(f"{property_name}=") else line)
        for line in lines
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([output]))

    with pytest.raises(SystemdCommandError, match=expected_fragment):
        lifecycle.alive()


class FailingRunner:
    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, "", "systemd user manager unavailable")


class UnloadedUnitRunner:
    def __init__(self, *, load_state: str = "not-found") -> None:
        self.load_state = load_state
        self.calls: list[list[str]] = []

    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        command = list(args)
        self.calls.append(command)
        if "--property=LoadState" in command:
            requested = [item for item in command if item.startswith("--property=")]
            if len(requested) == 1:
                return subprocess.CompletedProcess(
                    command, 0, f"LoadState={self.load_state}" + "\n", ""
                )
            if self.load_state == "not-found":
                snapshot = properties(
                    active_state="inactive", sub_state="dead", exec_code="0"
                ).replace(f"ControlGroup={CGROUP}", "ControlGroup=")
            else:
                snapshot = properties()
            snapshot = snapshot.replace("LoadState=loaded", f"LoadState={self.load_state}")
            return subprocess.CompletedProcess(command, 0, snapshot + "\n", "")
        return subprocess.CompletedProcess(command, 1, "", "unit has been unloaded")


def test_systemd_lifecycle_reports_systemctl_failure(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FailingRunner())

    with pytest.raises(SystemdCommandError, match="manager unavailable"):
        lifecycle.alive()


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("alive", False),
        ("active_processes", 0),
        ("wait_for_empty", True),
        ("close", None),
    ],
)
def test_systemd_lifecycle_accepts_only_confirmed_unloaded_unit_with_absent_cgroup(
    tmp_path: Path,
    operation: str,
    expected: object,
) -> None:
    runner = UnloadedUnitRunner()
    lifecycle = make_lifecycle(tmp_path, runner)

    if operation == "close":
        lifecycle.close()
        lifecycle.close()
    elif operation == "wait_for_empty":
        assert lifecycle.wait_for_empty(timeout=0) is expected
    else:
        assert getattr(lifecycle, operation)() is expected

    assert len(runner.calls) == 2
    assert runner.calls[1][-1] == "--property=LoadState"


def test_systemd_lifecycle_does_not_accept_unloaded_unit_while_cgroup_exists(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("", encoding="ascii")
    runner = UnloadedUnitRunner()
    lifecycle = make_lifecycle(tmp_path, runner, command_timeout=0.01)

    with pytest.raises(SystemdCommandError, match="unit has been unloaded"):
        lifecycle.alive()

    assert cgroup_dir.is_dir()


def test_systemd_lifecycle_waits_for_cgroup_removal_after_unit_unload(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("", encoding="ascii")
    runner = UnloadedUnitRunner()

    def remove_cgroup(_delay: float) -> None:
        (cgroup_dir / "cgroup.procs").unlink()
        cgroup_dir.rmdir()

    lifecycle = SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=runner,
        cgroup_root=tmp_path / "cgroup",
        proc_root=tmp_path / "proc",
        command_timeout=0.1,
        poll_interval=0.001,
        sleep=remove_cgroup,
    )

    assert not lifecycle.alive()
    assert not cgroup_dir.exists()


def test_systemd_lifecycle_rejects_unexpected_load_state(
    tmp_path: Path,
) -> None:
    runner = UnloadedUnitRunner(load_state="masked")
    lifecycle = make_lifecycle(tmp_path, runner)

    with pytest.raises(SystemdCommandError, match="LoadState"):
        lifecycle.alive()


def test_systemd_lifecycle_wait_reports_unknown_status_after_confirmed_unload(
    tmp_path: Path,
) -> None:
    lifecycle = make_lifecycle(tmp_path, UnloadedUnitRunner())

    with pytest.raises(SystemdExitStatusUnavailableError, match="code de terminaison indisponible"):
        lifecycle.wait(timeout=1)


def test_systemd_lifecycle_wait_raises_timeout(tmp_path: Path) -> None:
    clock_values = iter((0.0, 2.0))
    lifecycle = SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=FakeRunner(),
        monotonic=lambda: next(clock_values),
        sleep=lambda _: None,
    )

    with pytest.raises(subprocess.TimeoutExpired):
        lifecycle.wait(timeout=1.0)


def test_systemd_lifecycle_rejects_invalid_cgroup_process_list(tmp_path: Path) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("not-a-pid\n", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.procs invalide"):
        lifecycle.active_processes()


def test_systemd_lifecycle_rejects_invalid_memory_counter(tmp_path: Path) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "memory.current").write_text("not-an-integer", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"memory.current impossible"):
        lifecycle.memory_usage_mb()


@pytest.mark.parametrize(
    ("active_state", "sub_state"),
    [("activating", "start"), ("deactivating", "stop-sigterm")],
)
def test_systemd_lifecycle_treats_transitional_states_as_alive(
    tmp_path: Path, active_state: str, sub_state: str
) -> None:
    lifecycle = make_lifecycle(
        tmp_path, FakeRunner([properties(active_state=active_state, sub_state=sub_state)])
    )

    assert lifecycle.alive()
    assert lifecycle.returncode is None


def test_systemd_lifecycle_rejects_unknown_active_state(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FakeRunner([properties(active_state="mystery")]))

    with pytest.raises(SystemdCommandError, match="ActiveState systemd inconnu"):
        lifecycle.alive()


def test_systemd_lifecycle_missing_cgroup_is_unknown_while_unit_is_active(
    tmp_path: Path,
) -> None:
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match="cgroup absent"):
        lifecycle.active_processes()


def test_systemd_lifecycle_accepts_unbounded_swap_metadata_after_worker_stops(
    tmp_path: Path,
) -> None:
    terminal = (
        properties(
            active_state="inactive",
            sub_state="dead",
            exec_code="1",
            exec_status="0",
        )
        .replace(f"ControlGroup={CGROUP}", "ControlGroup=")
        .replace("MemorySwapMax=0", "MemorySwapMax=infinity")
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([terminal]))

    assert not lifecycle.alive()
    assert lifecycle.active_processes() == 0
    assert lifecycle.wait_for_empty(timeout=0)
    lifecycle.close()


def test_systemd_lifecycle_rejects_unbounded_swap_limit_while_worker_is_active(
    tmp_path: Path,
) -> None:
    output = properties().replace("MemorySwapMax=0", "MemorySwapMax=infinity")
    lifecycle = make_lifecycle(tmp_path, FakeRunner([output]))

    with pytest.raises(SystemdCommandError, match="MemorySwapMax"):
        lifecycle.alive()


def test_systemd_lifecycle_missing_cgroup_is_empty_only_after_terminal_state(
    tmp_path: Path,
) -> None:
    terminal = properties(active_state="inactive", sub_state="dead", exec_status="0").replace(
        f"ControlGroup={CGROUP}", "ControlGroup="
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([terminal]))

    assert lifecycle.active_processes() == 0
    assert lifecycle.wait_for_empty(timeout=0)


def test_systemd_lifecycle_rejects_missing_procs_file_in_existing_cgroup(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup\.procs absent"):
        lifecycle.active_processes()


def test_systemd_lifecycle_counts_nested_cgroup_processes(tmp_path: Path) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    nested = cgroup_dir / "child"
    nested.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("4123\n", encoding="ascii")
    (nested / "cgroup.procs").write_text("4124\n", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.active_processes() == 2


def test_systemd_lifecycle_wait_for_empty_requires_terminal_and_empty_cgroup(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("", encoding="ascii")
    terminal = properties(active_state="inactive", sub_state="dead", exec_status="0").replace(
        f"ControlGroup={CGROUP}", "ControlGroup="
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([properties(), terminal]))

    assert lifecycle.wait_for_empty(timeout=1)


def test_systemd_lifecycle_wait_for_empty_does_not_accept_active_empty_cgroup(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert not lifecycle.wait_for_empty(timeout=0)


def test_systemd_lifecycle_close_refuses_active_unit_even_with_empty_cgroup(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(ContainmentNotEmptyError, match=r"unité .* encore active"):
        lifecycle.close()


def test_systemd_lifecycle_close_refuses_nonempty_terminal_cgroup(
    tmp_path: Path,
) -> None:
    cgroup_dir = tmp_path / "cgroup" / CGROUP.lstrip("/")
    cgroup_dir.mkdir(parents=True)
    (cgroup_dir / "cgroup.procs").write_text("4124\n", encoding="ascii")
    terminal = properties(active_state="inactive", sub_state="dead", exec_status="0").replace(
        f"ControlGroup={CGROUP}", "ControlGroup="
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([terminal]))

    with pytest.raises(ContainmentNotEmptyError, match="1 processus encore actifs"):
        lifecycle.close()


def test_systemd_lifecycle_close_is_idempotent_after_terminal_empty_state(
    tmp_path: Path,
) -> None:
    terminal = properties(active_state="inactive", sub_state="dead", exec_status="0").replace(
        f"ControlGroup={CGROUP}", "ControlGroup="
    )
    lifecycle = make_lifecycle(tmp_path, FakeRunner([terminal]))

    lifecycle.close()
    lifecycle.close()

    with pytest.raises(SystemdCommandError, match="déjà fermé"):
        lifecycle.alive()


def test_systemd_lifecycle_wait_without_timeout_is_not_capped_by_command_timeout(
    tmp_path: Path,
) -> None:
    terminal = properties(active_state="inactive", sub_state="dead", exec_status="9").replace(
        f"ControlGroup={CGROUP}", "ControlGroup="
    )
    runner = FakeRunner([properties(), terminal])
    lifecycle = make_lifecycle(tmp_path, runner)

    assert lifecycle.wait(timeout=None) == 9
    assert len(runner.calls) == 2


@pytest.mark.parametrize(("exec_code", "signal_number"), [("2", "9"), ("3", "11")])
def test_systemd_lifecycle_maps_signal_termination_to_negative_returncode(
    tmp_path: Path, exec_code: str, signal_number: str
) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner(
            [
                properties(
                    active_state="failed",
                    sub_state="failed",
                    exec_code=exec_code,
                    exec_status=signal_number,
                )
            ]
        ),
    )

    assert lifecycle.returncode == -int(signal_number)


@pytest.mark.parametrize(
    ("exec_code", "exec_status", "expected_message", "expected_exception"),
    [
        ("0", "0", "aucun code de terminaison", WorkerExitStatusUnavailableError),
        ("8", "0", "non pris en charge", SystemdCommandError),
        ("2", "0", "signal positif", SystemdCommandError),
    ],
)
def test_systemd_lifecycle_rejects_unusable_termination_metadata(
    tmp_path: Path,
    exec_code: str,
    exec_status: str,
    expected_message: str,
    expected_exception: type[Exception],
) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner(
            [
                properties(
                    active_state="inactive",
                    sub_state="dead",
                    exec_code=exec_code,
                    exec_status=exec_status,
                )
            ]
        ),
    )

    with pytest.raises(expected_exception, match=expected_message):
        _ = lifecycle.returncode


def test_systemd_lifecycle_identifies_cgroup_memory_source(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.memory_usage_source == "cgroup_memory_current"
