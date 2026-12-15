"""Real systemd transient-service probe for launcher-death containment.

The probe creates only its own user service and processes. It verifies that
SIGKILL of the service MainPID causes KillMode=control-group to remove a worker
and a detached child from the same cgroup. It never changes project data or
system-wide systemd configuration.
"""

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

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def run(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str]:
    # Callers construct these arguments from fixed executables and probe-owned paths.
    return subprocess.run(args, check=False, capture_output=True, text=True, timeout=timeout)  # noqa: S603


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def process_alive(pid: int) -> bool:
    """Return True only for a process that can still execute."""
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return False
    state = stat.rsplit(")", 1)[1].strip().split()[0]
    return state != "Z"


def cgroup_path(pid: int) -> str | None:
    try:
        lines = pathlib.Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return None
    for line in lines:
        if line.startswith("0::"):
            return line[3:]
    return None


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_SERVICE_OWNER_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "service_created": False,
        "main_pid_matches_launcher": False,
        "kill_mode_verified": False,
        "memory_max_verified": False,
        "worker_placed": False,
        "detached_child_placed": False,
        "launcher_killed": False,
        "service_stopped": False,
        "worker_gone": False,
        "detached_child_gone": False,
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
        report["reason"] = "systemd user manager is unavailable: " + manager.stderr.strip()
        return emit(report, 2)

    report["status"] = "FAILED"
    unit = f"sensoriq-service-owner-{os.getpid()}-{uuid.uuid4().hex[:8]}.service"
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-service-owner-"))
    launcher_file = root / "launcher.py"
    worker_file = root / "worker.py"
    launcher_marker = root / "launcher.json"
    worker_marker = root / "worker.json"

    worker_file.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import subprocess
            import sys
            import time
            from pathlib import Path

            marker = Path(sys.argv[1])
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(300)"],
                start_new_session=True,
            )
            marker.write_text(json.dumps({
                "worker_pid": os.getpid(),
                "child_pid": child.pid,
            }), encoding="utf-8")
            time.sleep(300)
            """
        ),
        encoding="utf-8",
    )
    launcher_file.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import subprocess
            import sys
            from pathlib import Path

            worker_file, launcher_marker, worker_marker = sys.argv[1:4]
            worker = subprocess.Popen([
                sys.executable, worker_file, worker_marker
            ])
            Path(launcher_marker).write_text(json.dumps({
                "launcher_pid": os.getpid(),
                "worker_pid": worker.pid,
            }), encoding="utf-8")
            worker.wait()
            """
        ),
        encoding="utf-8",
    )

    launcher_pid: int | None = None
    worker_pid: int | None = None
    child_pid: int | None = None
    preserve_diagnostics = True

    try:
        started = run(
            [
                systemd_run,
                "--user",
                "--no-block",
                f"--unit={unit}",
                "--property=Type=exec",
                "--property=KillMode=control-group",
                f"--property=MemoryMax={MEMORY_LIMIT_BYTES}",
                sys.executable,
                str(launcher_file),
                str(worker_file),
                str(launcher_marker),
                str(worker_marker),
            ]
        )
        if started.returncode != 0:
            report["reason"] = "systemd-run failed: " + started.stderr.strip()
            return emit(report, 1)
        report["service_created"] = True

        if not wait_until(lambda: launcher_marker.exists() and worker_marker.exists(), 20):
            report["reason"] = "launcher or worker did not publish its PID marker"
            return emit(report, 1)

        launcher_data = json.loads(launcher_marker.read_text(encoding="utf-8"))
        worker_data = json.loads(worker_marker.read_text(encoding="utf-8"))
        launcher_pid = int(launcher_data["launcher_pid"])
        worker_pid = int(worker_data["worker_pid"])
        child_pid = int(worker_data["child_pid"])

        properties = run(
            [
                systemctl,
                "--user",
                "show",
                unit,
                "--property=MainPID",
                "--property=ControlGroup",
                "--property=KillMode",
                "--property=MemoryMax",
            ]
        )
        if properties.returncode != 0:
            report["reason"] = "cannot inspect service: " + properties.stderr.strip()
            report["systemctl_properties_stderr"] = properties.stderr.strip()
            return emit(report, 1)

        # Parse by property name: systemctl --value does not guarantee the
        # requested property order across systemd versions.
        property_values = {}
        for line in properties.stdout.splitlines():
            name, separator, value = line.partition("=")
            if separator:
                property_values[name] = value.strip()
        report["systemctl_properties"] = property_values
        required_properties = {"MainPID", "ControlGroup", "KillMode", "MemoryMax"}
        missing_properties = sorted(required_properties - property_values.keys())
        if missing_properties:
            report["reason"] = (
                "systemctl omitted required properties: " + ", ".join(missing_properties)
            )
            return emit(report, 1)

        main_pid = property_values["MainPID"]
        control_group = property_values["ControlGroup"]
        kill_mode = property_values["KillMode"]
        memory_max = property_values["MemoryMax"]
        report["main_pid_matches_launcher"] = main_pid == str(launcher_pid)
        report["kill_mode_verified"] = kill_mode == "control-group"

        cgroup_dir = pathlib.Path("/sys/fs/cgroup") / control_group.lstrip("/")
        memory_file = cgroup_dir / "memory.max"
        report["memory_max_verified"] = (
            memory_max == str(MEMORY_LIMIT_BYTES)
            and memory_file.is_file()
            and memory_file.read_text(encoding="utf-8").strip() == str(MEMORY_LIMIT_BYTES)
        )
        report["worker_placed"] = cgroup_path(worker_pid) == control_group
        report["detached_child_placed"] = cgroup_path(child_pid) == control_group

        if not (
            report["main_pid_matches_launcher"]
            and report["kill_mode_verified"]
            and report["memory_max_verified"]
            and report["worker_placed"]
            and report["detached_child_placed"]
        ):
            report["reason"] = "preconditions for the launcher-death test were not met"
            return emit(report, 1)

        os.kill(launcher_pid, signal.SIGKILL)
        report["launcher_killed"] = True

        def service_inactive() -> bool:
            state = run([systemctl, "--user", "show", unit, "--property=ActiveState", "--value"])
            return state.returncode == 0 and state.stdout.strip() in {"inactive", "failed"}

        report["service_stopped"] = wait_until(service_inactive, 15)
        report["worker_gone"] = wait_until(lambda: not process_alive(worker_pid), 15)
        report["detached_child_gone"] = wait_until(lambda: not process_alive(child_pid), 15)

        required = (
            "service_created",
            "main_pid_matches_launcher",
            "kill_mode_verified",
            "memory_max_verified",
            "worker_placed",
            "detached_child_placed",
            "launcher_killed",
            "service_stopped",
            "worker_gone",
            "detached_child_gone",
        )
        if all(report[key] is True for key in required):
            report["status"] = "AVAILABLE"
            report["reason"] = (
                "SIGKILL of the service MainPID stopped the service and removed "
                "the worker and detached child from its control group"
            )
            preserve_diagnostics = False
            return emit(report, 0)

        report["reason"] = "one or more service-owner lifecycle checks failed"
        return emit(report, 1)

    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        report["reason"] = f"{type(error).__name__}: {error}"
        return emit(report, 1)
    finally:
        run([systemctl, "--user", "stop", unit], timeout=12)
        if preserve_diagnostics:
            report["diagnostic_directory"] = str(root)
            print(f"Diagnostic files retained at: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
