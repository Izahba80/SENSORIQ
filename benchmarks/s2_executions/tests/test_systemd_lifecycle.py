"""Tests for the isolated systemd service lifecycle adapter."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from benchmarks.s2_executions.systemd_lifecycle import (
    SystemdCommandError,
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
    exec_code: str = "1",
    exec_status: str = "0",
    memory_max: str = "67108864",
    memory_swap_max: str = "0",
) -> str:
    return "\n".join(
        (
            f"MainPID={main_pid}",
            f"ActiveState={active_state}",
            f"SubState={sub_state}",
            f"ControlGroup={CGROUP}",
            "KillMode=control-group",
            f"MemoryMax={memory_max}",
            f"MemorySwapMax={memory_swap_max}",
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


def make_lifecycle(tmp_path: Path, runner: FakeRunner) -> SystemdServiceWorkerLifecycle:
    return SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        main_pid=4123,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=runner,
        cgroup_root=tmp_path / "cgroup",
        proc_root=tmp_path / "proc",
        sleep=lambda _: None,
    )


def test_systemd_lifecycle_reads_worker_identity_and_state(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.pid == 4123
    assert lifecycle.alive()
    assert lifecycle.returncode is None


@pytest.mark.parametrize("sub_state", ["exited", "dead", "start"])
def test_systemd_lifecycle_rejects_inconsistent_active_substate(
    tmp_path: Path, sub_state: str
) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner([properties(active_state="active", sub_state=sub_state)]),
    )

    with pytest.raises(SystemdCommandError, match="ActiveState=active incohérent"):
        lifecycle.alive()


@pytest.mark.parametrize("active_state", ["activating", "deactivating", "reloading"])
def test_systemd_lifecycle_reports_transitional_states_as_alive(
    tmp_path: Path, active_state: str
) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner([properties(active_state=active_state, sub_state="start")]),
    )

    assert lifecycle.alive() is True
    assert lifecycle.returncode is None


@pytest.mark.parametrize("active_state", ["unknown", "maintenance"])
def test_systemd_lifecycle_rejects_unrecognized_active_state(
    tmp_path: Path, active_state: str
) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner([properties(active_state=active_state, sub_state="dead")]),
    )

    with pytest.raises(SystemdCommandError, match="ActiveState systemd inattendu"):
        lifecycle.alive()


def test_systemd_lifecycle_pid_remains_stable_after_worker_exit(tmp_path: Path) -> None:
    runner = FakeRunner([properties(main_pid="0", active_state="inactive", sub_state="dead")])
    lifecycle = make_lifecycle(tmp_path, runner)

    assert lifecycle.pid == 4123
    assert lifecycle.returncode == 0
    assert lifecycle.pid == 4123


def test_systemd_lifecycle_maps_normal_exit_code(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(
        tmp_path,
        FakeRunner([properties(active_state="inactive", sub_state="dead", exec_status="7")]),
    )

    assert lifecycle.returncode == 7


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
    ("exec_code", "exec_status", "expected_message"),
    [
        ("0", "0", "aucun code de terminaison"),
        ("8", "0", "non pris en charge"),
        ("2", "0", "signal positif"),
    ],
)
def test_systemd_lifecycle_rejects_unusable_termination_metadata(
    tmp_path: Path, exec_code: str, exec_status: str, expected_message: str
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

    with pytest.raises(SystemdCommandError, match=expected_message):
        _ = lifecycle.returncode


def test_systemd_lifecycle_waits_for_terminal_unit_state(tmp_path: Path) -> None:
    runner = FakeRunner(
        [
            properties(active_state="active"),
            properties(
                active_state="inactive",
                sub_state="dead",
                exec_status="7",
                memory_max="infinity",
                memory_swap_max="infinity",
            ).replace(f"ControlGroup={CGROUP}", "ControlGroup="),
        ]
    )
    lifecycle = make_lifecycle(tmp_path, runner)

    assert lifecycle.wait(timeout=1) == 7
    assert len(runner.calls) == 2


def test_wait_without_timeout_has_no_overall_deadline(tmp_path: Path) -> None:
    runner = FakeRunner(
        [
            properties(active_state="active"),
            properties(active_state="inactive", sub_state="dead", exec_status="4"),
        ]
    )

    def unexpected_clock_read() -> float:
        raise AssertionError("monotonic ne doit pas servir à borner wait(timeout=None)")

    lifecycle = SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        main_pid=4123,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=runner,
        monotonic=unexpected_clock_read,
        sleep=lambda _: None,
    )

    assert lifecycle.wait() == 4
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
    assert lifecycle.cgroup_memory_usage_mb() == 3.0
    assert not hasattr(lifecycle, "rss_memory_usage_mb")


@pytest.mark.parametrize(
    "contents",
    [
        "1:name=systemd:/user.slice/example.service\\n",
        "0::/user.slice/other.service\\n0::/user.slice/sensoriq-worker-g1.service\\n",
    ],
)
def test_systemd_lifecycle_rejects_missing_or_ambiguous_unified_cgroup(
    tmp_path: Path,
    contents: str,
) -> None:
    proc_dir = tmp_path / "proc" / "4123"
    proc_dir.mkdir(parents=True)
    (proc_dir / "cgroup").write_text(contents, encoding="utf-8")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match="cgroup v2 absente ou ambiguë"):
        lifecycle.contains(4123)


def test_systemd_lifecycle_counts_processes_in_nested_cgroups(tmp_path: Path) -> None:
    root = tmp_path / "cgroup" / CGROUP.lstrip("/")
    nested = root / "nested"
    deeper = nested / "deeper"
    deeper.mkdir(parents=True)
    (root / "cgroup.procs").write_text("4123\n", encoding="ascii")
    (nested / "cgroup.procs").write_text("4124\n", encoding="ascii")
    (deeper / "cgroup.procs").write_text("4125\n4126\n", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    assert lifecycle.active_processes() == 4


def test_systemd_lifecycle_rejects_missing_root_cgroup_procs(tmp_path: Path) -> None:
    root = tmp_path / "cgroup" / CGROUP.lstrip("/")
    root.mkdir(parents=True)
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.procs absent"):
        lifecycle.active_processes()


def test_systemd_lifecycle_rejects_missing_nested_cgroup_procs(tmp_path: Path) -> None:
    root = tmp_path / "cgroup" / CGROUP.lstrip("/")
    nested = root / "nested"
    nested.mkdir(parents=True)
    (root / "cgroup.procs").write_text("4123\n", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.procs absent"):
        lifecycle.active_processes()


def test_systemd_lifecycle_rejects_invalid_pid_in_nested_cgroup(tmp_path: Path) -> None:
    root = tmp_path / "cgroup" / CGROUP.lstrip("/")
    nested = root / "nested"
    nested.mkdir(parents=True)
    (root / "cgroup.procs").write_text("4123\n", encoding="ascii")
    (nested / "cgroup.procs").write_text("not-a-pid\n", encoding="ascii")
    lifecycle = make_lifecycle(tmp_path, FakeRunner())

    with pytest.raises(SystemdCommandError, match=r"cgroup.procs invalide"):
        lifecycle.active_processes()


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
            main_pid=4123,
            expected_supervisor_unit=SUPERVISOR,
            expected_memory_max_bytes=67108864,
        )
    with pytest.raises(ValueError, match="control_group"):
        SystemdServiceWorkerLifecycle(
            WORKER,
            "/safe/../escape",
            main_pid=4123,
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


def test_systemd_lifecycle_reports_systemctl_failure(tmp_path: Path) -> None:
    lifecycle = make_lifecycle(tmp_path, FailingRunner())

    with pytest.raises(SystemdCommandError, match="manager unavailable"):
        lifecycle.alive()


class TimeoutRecordingRunner:
    def __init__(self) -> None:
        self.timeout: float | None = None

    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        self.timeout = timeout
        raise subprocess.TimeoutExpired(args, timeout)


def test_wait_bounds_systemctl_call_to_remaining_timeout(tmp_path: Path) -> None:
    runner = TimeoutRecordingRunner()
    lifecycle = SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        main_pid=4123,
        expected_supervisor_unit=SUPERVISOR,
        expected_memory_max_bytes=67108864,
        runner=runner,
        command_timeout=5.0,
        monotonic=lambda: 0.0,
        sleep=lambda _: None,
    )

    with pytest.raises(subprocess.TimeoutExpired) as error:
        lifecycle.wait(timeout=1.0)

    assert runner.timeout == 1.0
    assert error.value.timeout == 1.0


def test_systemd_lifecycle_wait_raises_timeout(tmp_path: Path) -> None:
    clock_values = iter((0.0, 2.0))
    lifecycle = SystemdServiceWorkerLifecycle(
        WORKER,
        CGROUP,
        main_pid=4123,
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
        lifecycle.cgroup_memory_usage_mb()
