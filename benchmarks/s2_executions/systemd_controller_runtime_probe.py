"""Runtime probe for the isolated systemd worker controller.

Run only on Linux with a working systemd user manager and cgroup v2 memory
controller. The probe creates uniquely named temporary services and processes.
It does not alter project data or system-wide systemd configuration.
"""

from __future__ import annotations

import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import uuid

from benchmarks.s2_executions.systemd_controller import SystemdWorkerController

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def run(
    args: list[str],
    timeout: float = 10.0,
) -> subprocess.CompletedProcess[str]:
    """Run a probe-owned command with a bounded timeout."""
    return subprocess.run(  # noqa: S603
        args,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def process_alive(pid: int) -> bool:
    """Return True only while a process can still execute."""
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return False
    state = stat.rsplit(")", 1)[1].strip().split()[0]
    return state != "Z"


def cgroup_is_empty(control_group: str) -> bool:
    """Verify the worker cgroup has no remaining processes."""
    if not control_group.startswith("/") or ".." in control_group.split("/"):
        return False
    cgroup_dir = pathlib.Path("/sys/fs/cgroup") / control_group.lstrip("/")
    events_path = cgroup_dir / "cgroup.events"
    try:
        output = events_path.read_text(encoding="ascii")
    except FileNotFoundError:
        return not cgroup_dir.exists()
    except OSError:
        return False
    populated = [
        line.partition(" ")[2] for line in output.splitlines() if line.startswith("populated ")
    ]
    return len(populated) == 1 and populated[0] == "0"


def show_properties(systemctl: str, unit: str, *names: str) -> dict[str, str]:
    result = run(
        [
            systemctl,
            "--user",
            "show",
            unit,
            "--no-pager",
            *(f"--property={name}" for name in names),
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"systemctl show {unit}: {result.stderr.strip()}")
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator:
            values[name] = value.strip()
    missing = sorted(set(names) - values.keys())
    if missing:
        raise RuntimeError(f"systemctl omitted properties for {unit}: {missing}")
    return values


def verify_worker_timeout_properties(systemctl: str, unit: str) -> dict[str, str]:
    """Verify the effective timeout properties loaded by the systemd manager."""
    expected = {
        "JobTimeoutUSec": "10s",
        "JobRunningTimeoutUSec": "15s",
        "TimeoutStartUSec": "15s",
    }
    actual = show_properties(systemctl, unit, *expected)
    mismatches = {
        name: {"expected": value, "actual": actual[name]}
        for name, value in expected.items()
        if actual[name] != value
    }
    if mismatches:
        raise RuntimeError(
            f"effective systemd timeout properties mismatch for {unit}: {mismatches}"
        )
    return actual


def unit_inactive(systemctl: str, unit: str) -> bool:
    try:
        state = show_properties(systemctl, unit, "ActiveState")["ActiveState"]
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    return state in {"inactive", "failed"}


def unit_loaded(systemctl: str, unit: str) -> bool:
    """Return whether systemd still has the transient unit loaded.

    Query failures deliberately propagate: an unknown load state must never
    be treated as proof that systemd has unloaded the unit.
    """
    state = show_properties(systemctl, unit, "LoadState")["LoadState"]
    if state not in {"loaded", "not-found"}:
        raise RuntimeError(f"unexpected LoadState for {unit}: {state!r}")
    return state == "loaded"


def cleanup_units(
    systemctl: str,
    active_units: list[str],
    created_units: list[str],
) -> list[str]:
    """Stop remaining probe units, then clear failed states for inactive units."""
    errors: list[str] = []
    for unit in reversed(active_units):
        try:
            result = run([systemctl, "--user", "stop", unit], timeout=15)
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(f"stop {unit}: {error}")
            continue
        if result.returncode != 0 and not unit_inactive(systemctl, unit):
            errors.append(f"stop {unit}: {result.stderr.strip() or result.returncode}")

    for unit in reversed(created_units):
        if not unit_inactive(systemctl, unit):
            errors.append(f"reset-failed skipped for non-terminal unit {unit}")
            continue
        try:
            loaded = unit_loaded(systemctl, unit)
        except (OSError, RuntimeError, subprocess.SubprocessError) as error:
            errors.append(f"load-state {unit}: {error}")
            continue
        if not loaded:
            # systemd automatically unloaded the transient unit after it stopped.
            continue
        try:
            result = run([systemctl, "--user", "reset-failed", unit], timeout=15)
        except (OSError, subprocess.SubprocessError) as error:
            errors.append(f"reset-failed {unit}: {error}")
            continue
        if result.returncode != 0:
            errors.append(f"reset-failed {unit}: {result.stderr.strip() or result.returncode}")
    return errors


def record_cleanup_failure(
    report: dict[str, object],
    cleanup_errors: list[str],
) -> None:
    """Make cleanup failures part of the probe result, never a warning only."""
    report["status"] = "FAILED"
    cleanup_reason = "systemd probe cleanup failed: " + "; ".join(cleanup_errors)
    previous_reason = report.get("reason")
    if previous_reason:
        report["reason"] = f"{previous_reason}; {cleanup_reason}"
    else:
        report["reason"] = cleanup_reason


def finalize_cleanup(
    report: dict[str, object],
    exit_code: int,
    cleanup_errors: list[str],
) -> tuple[int, bool]:
    """Apply cleanup failures to the probe result and preserve diagnostics."""
    if not cleanup_errors:
        return exit_code, False
    record_cleanup_failure(report, cleanup_errors)
    return 1, True


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_WORKER_CONTROLLER_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "supervisor_started": False,
        "worker_a_started": False,
        "worker_b_started": False,
        "worker_a_stopped_independently": False,
        "worker_b_survived_worker_a_stop": False,
        "supervisor_sigkill_sent": False,
        "worker_b_stopped_after_supervisor_sigkill": False,
        "worker_a_gone": False,
        "worker_a_child_gone": False,
        "worker_b_gone": False,
        "worker_b_child_gone": False,
    }

    if not sys.platform.startswith("linux"):
        report["reason"] = "Linux is required"
        return emit(report, 2)

    systemd_run = shutil.which("systemd-run")
    systemctl = shutil.which("systemctl")
    if not systemd_run or not systemctl:
        report["reason"] = "systemd-run and systemctl are required"
        return emit(report, 2)

    manager = run([systemctl, "--user", "is-system-running"])
    if manager.returncode not in (0, 1):
        report["reason"] = "systemd user manager unavailable: " + manager.stderr.strip()
        return emit(report, 2)

    report["status"] = "FAILED"
    token = f"{os.getpid()}-{uuid.uuid4().hex[:10]}"
    supervisor_unit = f"sensoriq-controller-supervisor-{token}.service"
    worker_a_unit = f"sensoriq-controller-worker-a-{token}.service"
    worker_b_unit = f"sensoriq-controller-worker-b-{token}.service"
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-controller-probe-"))
    supervisor_file = root / "supervisor.py"
    worker_file = root / "worker.py"
    supervisor_marker = root / "supervisor.json"
    worker_a_marker = root / "worker-a.json"
    worker_b_marker = root / "worker-b.json"
    preserve_diagnostics = True
    active_units: list[str] = []
    created_units: list[str] = []

    supervisor_file.write_text(
        textwrap.dedent(
            """
            import os
            import sys
            import time
            from pathlib import Path

            Path(sys.argv[1]).write_text(str(os.getpid()), encoding="utf-8")
            while True:
                time.sleep(1)
            """
        ),
        encoding="utf-8",
    )
    worker_file.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import subprocess
            import sys
            import time
            from pathlib import Path

            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(300)"],
                start_new_session=True,
            )
            Path(sys.argv[1]).write_text(
                json.dumps({"worker_pid": os.getpid(), "child_pid": child.pid}),
                encoding="utf-8",
            )
            while True:
                time.sleep(1)
            """
        ),
        encoding="utf-8",
    )

    exit_code = 1
    try:
        started = run(
            [
                systemd_run,
                "--user",
                "--quiet",
                "--no-block",
                f"--unit={supervisor_unit}",
                "--property=Type=exec",
                "--property=Restart=no",
                "--property=KillMode=control-group",
                "--",
                sys.executable,
                str(supervisor_file),
                str(supervisor_marker),
            ]
        )
        if started.returncode != 0:
            raise RuntimeError("cannot start test supervisor: " + started.stderr.strip())
        active_units.append(supervisor_unit)
        created_units.append(supervisor_unit)
        if not wait_until(supervisor_marker.exists, 15):
            raise RuntimeError("test supervisor did not publish its PID")
        supervisor_pid = int(supervisor_marker.read_text(encoding="utf-8"))
        supervisor_props = show_properties(
            systemctl,
            supervisor_unit,
            "MainPID",
            "ActiveState",
            "SubState",
            "ControlGroup",
        )
        if (
            supervisor_props["MainPID"] != str(supervisor_pid)
            or supervisor_props["ActiveState"] != "active"
            or supervisor_props["SubState"] not in {"running", "start"}
        ):
            raise RuntimeError("test supervisor properties do not match its process")
        report["supervisor_started"] = True
        report["supervisor_unit"] = supervisor_unit
        report["supervisor_pid"] = supervisor_pid
        report["supervisor_properties"] = supervisor_props

        controller = SystemdWorkerController()
        worker_a = controller.start_worker(
            unit_name=worker_a_unit,
            supervisor_unit=supervisor_unit,
            command=(sys.executable, str(worker_file), str(worker_a_marker)),
            memory_max_bytes=MEMORY_LIMIT_BYTES,
        )
        active_units.append(worker_a_unit)
        created_units.append(worker_a_unit)
        report["worker_a_started"] = True
        report["worker_a_timeout_properties"] = verify_worker_timeout_properties(
            systemctl, worker_a_unit
        )
        worker_b = controller.start_worker(
            unit_name=worker_b_unit,
            supervisor_unit=supervisor_unit,
            command=(sys.executable, str(worker_file), str(worker_b_marker)),
            memory_max_bytes=MEMORY_LIMIT_BYTES,
        )
        active_units.append(worker_b_unit)
        created_units.append(worker_b_unit)
        report["worker_b_started"] = True
        report["worker_b_timeout_properties"] = verify_worker_timeout_properties(
            systemctl, worker_b_unit
        )

        if not wait_until(
            lambda: worker_a_marker.exists() and worker_b_marker.exists(),
            15,
        ):
            raise RuntimeError("workers did not publish their PID markers")

        data_a = json.loads(worker_a_marker.read_text(encoding="utf-8"))
        data_b = json.loads(worker_b_marker.read_text(encoding="utf-8"))
        worker_a_pid = int(data_a["worker_pid"])
        child_a_pid = int(data_a["child_pid"])
        worker_b_pid = int(data_b["worker_pid"])
        child_b_pid = int(data_b["child_pid"])

        report["worker_a"] = {
            "unit": worker_a_unit,
            "pid": worker_a_pid,
            "child_pid": child_a_pid,
            "handle_pid": worker_a.pid,
            "control_group": worker_a.control_group,
            "active_processes": worker_a.active_processes(),
            "memory_usage_mb": worker_a.memory_usage_mb(),
            "child_in_cgroup": worker_a.contains(child_a_pid),
        }
        report["worker_b"] = {
            "unit": worker_b_unit,
            "pid": worker_b_pid,
            "child_pid": child_b_pid,
            "handle_pid": worker_b.pid,
            "control_group": worker_b.control_group,
            "active_processes": worker_b.active_processes(),
            "memory_usage_mb": worker_b.memory_usage_mb(),
            "child_in_cgroup": worker_b.contains(child_b_pid),
        }

        worker_a_ready = (
            worker_a_pid == worker_a.pid
            and worker_a.active_processes() >= 2
            and worker_a.contains(child_a_pid)
        )
        worker_b_ready = (
            worker_b_pid == worker_b.pid
            and worker_b.active_processes() >= 2
            and worker_b.contains(child_b_pid)
        )
        workers_have_distinct_cgroups = worker_a.control_group != worker_b.control_group
        report["workers_have_distinct_cgroups"] = workers_have_distinct_cgroups
        if not (worker_a_ready and worker_b_ready and workers_have_distinct_cgroups):
            raise RuntimeError("worker identity or cgroup membership check failed")

        worker_a.terminate()
        worker_a.wait(timeout=15)
        report["worker_a_stopped_independently"] = wait_until(
            lambda: unit_inactive(systemctl, worker_a_unit),
            15,
        )
        report["worker_a_gone"] = wait_until(
            lambda: not process_alive(worker_a_pid),
            15,
        )
        report["worker_a_child_gone"] = wait_until(
            lambda: not process_alive(child_a_pid),
            15,
        )
        report["worker_a_cgroup_empty_after_stop"] = wait_until(
            lambda: cgroup_is_empty(worker_a.control_group),
            15,
        )
        report["worker_b_survived_worker_a_stop"] = (
            worker_b.alive() and process_alive(worker_b_pid) and process_alive(child_b_pid)
        )
        active_units.remove(worker_a_unit)

        if not all(
            report[key] is True
            for key in (
                "worker_a_stopped_independently",
                "worker_a_gone",
                "worker_a_child_gone",
                "worker_a_cgroup_empty_after_stop",
                "worker_b_survived_worker_a_stop",
            )
        ):
            raise RuntimeError("independent worker stop or isolation check failed")

        os.kill(supervisor_pid, signal.SIGKILL)
        report["supervisor_sigkill_sent"] = True
        report["supervisor_inactive_after_sigkill"] = wait_until(
            lambda: unit_inactive(systemctl, supervisor_unit),
            15,
        )
        report["worker_b_stopped_after_supervisor_sigkill"] = wait_until(
            lambda: unit_inactive(systemctl, worker_b_unit),
            15,
        )
        worker_b.wait(timeout=15)
        report["worker_b_gone"] = wait_until(
            lambda: not process_alive(worker_b_pid),
            15,
        )
        report["worker_b_child_gone"] = wait_until(
            lambda: not process_alive(child_b_pid),
            15,
        )
        report["worker_b_cgroup_empty_after_supervisor_sigkill"] = wait_until(
            lambda: cgroup_is_empty(worker_b.control_group),
            15,
        )
        active_units.remove(worker_b_unit)
        active_units.remove(supervisor_unit)

        required = (
            "supervisor_started",
            "worker_a_started",
            "worker_b_started",
            "worker_a_stopped_independently",
            "worker_b_survived_worker_a_stop",
            "supervisor_sigkill_sent",
            "supervisor_inactive_after_sigkill",
            "worker_b_stopped_after_supervisor_sigkill",
            "worker_a_gone",
            "worker_a_child_gone",
            "worker_a_cgroup_empty_after_stop",
            "worker_b_gone",
            "worker_b_child_gone",
            "worker_b_cgroup_empty_after_supervisor_sigkill",
        )
        if all(report.get(key) is True for key in required):
            report["status"] = "AVAILABLE"
            report["reason"] = (
                "two worker services were isolated; stopping one preserved the other; "
                "SIGKILL of the supervisor removed the remaining worker and child"
            )
            preserve_diagnostics = False
            exit_code = 0
        else:
            raise RuntimeError("one or more systemd worker controller checks failed")

    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as error:
        report["reason"] = f"{type(error).__name__}: {error}"
        exit_code = 1
    finally:
        cleanup_errors = cleanup_units(systemctl, active_units, created_units)
        exit_code, cleanup_failed = finalize_cleanup(report, exit_code, cleanup_errors)
        if cleanup_failed:
            preserve_diagnostics = True
        if preserve_diagnostics:
            report["diagnostic_directory"] = str(root)
            print(f"Diagnostic files retained at: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)

    return emit(report, exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
