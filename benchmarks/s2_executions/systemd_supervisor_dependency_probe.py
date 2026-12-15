"""Real systemd-user dependency probe for supervisor-owned worker services.

Creates only uniquely named transient user services and probe-owned processes.
It verifies that worker units are bound to a supervisor unit and that systemd
removes worker cgroups on supervisor stop/failure, including SIGKILL.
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


def run(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    """Run a probe-owned system command with bounded execution time."""
    return subprocess.run(args, check=False, capture_output=True, text=True, timeout=timeout)  # noqa: S603


def wait_until(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def process_alive(pid: int) -> bool:
    """Return True only while the process can still execute."""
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


def properties(systemctl: str, unit: str) -> dict[str, str]:
    result = run(
        [
            systemctl,
            "--user",
            "show",
            unit,
            "--property=MainPID",
            "--property=ActiveState",
            "--property=SubState",
            "--property=ControlGroup",
            "--property=KillMode",
            "--property=MemoryMax",
            "--property=BindsTo",
            "--property=After",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"systemctl show {unit} failed: {result.stderr.strip()}")
    parsed: dict[str, str] = {}
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator:
            parsed[name] = value.strip()
    return parsed


def unit_inactive(systemctl: str, unit: str) -> bool:
    try:
        state = properties(systemctl, unit).get("ActiveState")
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    return state in {"inactive", "failed"}


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_SUPERVISOR_DEPENDENCY_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "normal_stop": {},
        "supervisor_sigkill": {},
        "worker_sigkill": {},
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
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-systemd-supervisor-"))
    supervisor_file = root / "supervisor.py"
    bootstrap_file = root / "bootstrap.py"
    worker_file = root / "worker.py"
    supervisor_marker = root / "supervisor.json"
    bootstrap_marker = root / "bootstrap.json"
    worker_marker = root / "worker.json"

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
    bootstrap_file.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import sys
            from pathlib import Path

            worker_file, bootstrap_marker, worker_marker = sys.argv[1:4]
            Path(bootstrap_marker).write_text(
                json.dumps({"bootstrap_pid": os.getpid()}), encoding="utf-8"
            )
            os.execvpe(
                sys.executable,
                [sys.executable, worker_file, worker_marker],
                os.environ.copy(),
            )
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

    active_units: set[str] = set()
    preserve_diagnostics = True

    def start_pair(label: str) -> dict[str, object]:
        token = f"{os.getpid()}-{uuid.uuid4().hex[:8]}-{label}"
        supervisor_unit = f"sensoriq-supervisor-probe-{token}.service"
        worker_unit = f"sensoriq-worker-probe-{token}.service"
        sup_marker = root / f"supervisor-{label}.json"
        boot_marker = root / f"bootstrap-{label}.json"
        work_marker = root / f"worker-{label}.json"

        started = run(
            [
                systemd_run,
                "--user",
                "--no-block",
                f"--unit={supervisor_unit}",
                "--property=Type=exec",
                "--property=KillMode=control-group",
                "--property=Restart=no",
                sys.executable,
                str(supervisor_file),
                str(sup_marker),
            ]
        )
        if started.returncode != 0:
            raise RuntimeError("starting supervisor unit failed: " + started.stderr.strip())
        active_units.add(supervisor_unit)
        if not wait_until(sup_marker.exists, 15):
            raise RuntimeError("supervisor did not publish its PID")

        started = run(
            [
                systemd_run,
                "--user",
                "--no-block",
                f"--unit={worker_unit}",
                "--property=Type=exec",
                "--property=KillMode=control-group",
                f"--property=MemoryMax={MEMORY_LIMIT_BYTES}",
                f"--property=BindsTo={supervisor_unit}",
                f"--property=After={supervisor_unit}",
                sys.executable,
                str(bootstrap_file),
                str(worker_file),
                str(boot_marker),
                str(work_marker),
            ]
        )
        if started.returncode != 0:
            raise RuntimeError("starting worker unit failed: " + started.stderr.strip())
        active_units.add(worker_unit)
        if not wait_until(lambda: boot_marker.exists() and work_marker.exists(), 20):
            raise RuntimeError("bootstrap or worker did not publish its PID")

        supervisor_pid = int(sup_marker.read_text(encoding="utf-8"))
        bootstrap_pid = int(json.loads(boot_marker.read_text(encoding="utf-8"))["bootstrap_pid"])
        worker_data = json.loads(work_marker.read_text(encoding="utf-8"))
        worker_pid = int(worker_data["worker_pid"])
        child_pid = int(worker_data["child_pid"])
        supervisor_props = properties(systemctl, supervisor_unit)
        worker_props = properties(systemctl, worker_unit)

        supervisor_cgroup = supervisor_props.get("ControlGroup", "")
        worker_cgroup = worker_props.get("ControlGroup", "")
        memory_file = pathlib.Path("/sys/fs/cgroup") / worker_cgroup.lstrip("/")
        memory_max_file = memory_file / "memory.max"

        checks = {
            "supervisor_main_pid_matches": supervisor_props.get("MainPID") == str(supervisor_pid),
            "worker_main_pid_matches_exec_pid": (
                worker_props.get("MainPID") == str(bootstrap_pid) == str(worker_pid)
            ),
            "worker_binds_to_supervisor": supervisor_unit in worker_props.get("BindsTo", "").split(),
            "worker_after_supervisor": supervisor_unit in worker_props.get("After", "").split(),
            "worker_kill_mode_verified": worker_props.get("KillMode") == "control-group",
            "worker_memory_max_verified": (
                worker_props.get("MemoryMax") == str(MEMORY_LIMIT_BYTES)
                and memory_max_file.is_file()
                and memory_max_file.read_text(encoding="utf-8").strip()
                == str(MEMORY_LIMIT_BYTES)
            ),
            "worker_in_worker_cgroup": cgroup_path(worker_pid) == worker_cgroup,
            "child_in_worker_cgroup": cgroup_path(child_pid) == worker_cgroup,
            "worker_cgroup_distinct": bool(worker_cgroup and worker_cgroup != supervisor_cgroup),
        }
        return {
            "supervisor_unit": supervisor_unit,
            "worker_unit": worker_unit,
            "supervisor_pid": supervisor_pid,
            "bootstrap_pid": bootstrap_pid,
            "worker_pid": worker_pid,
            "child_pid": child_pid,
            "supervisor_properties": supervisor_props,
            "worker_properties": worker_props,
            "checks": checks,
        }

    def stop_pair(pair: dict[str, object]) -> None:
        for key in ("worker_unit", "supervisor_unit"):
            unit = str(pair[key])
            run([systemctl, "--user", "stop", unit], timeout=15)
            active_units.discard(unit)

    def wait_gone(pid: int) -> bool:
        return wait_until(lambda: not process_alive(pid), 15)

    try:
        normal = start_pair("normal")
        report["normal_stop"] = normal
        if not all(normal["checks"].values()):
            raise RuntimeError("normal-stop scenario preconditions failed")
        run([systemctl, "--user", "stop", str(normal["supervisor_unit"])], timeout=15)
        normal["supervisor_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, str(normal["supervisor_unit"])), 15
        )
        normal["worker_unit_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, str(normal["worker_unit"])), 15
        )
        normal["worker_gone"] = wait_gone(int(normal["worker_pid"]))
        normal["detached_child_gone"] = wait_gone(int(normal["child_pid"]))
        active_units.discard(str(normal["worker_unit"]))
        active_units.discard(str(normal["supervisor_unit"]))
        if not all(
            normal[key]
            for key in (
                "supervisor_inactive",
                "worker_unit_inactive",
                "worker_gone",
                "detached_child_gone",
            )
        ):
            raise RuntimeError("normal stop did not remove the worker cgroup")

        killed = start_pair("supervisor-kill")
        report["supervisor_sigkill"] = killed
        if not all(killed["checks"].values()):
            raise RuntimeError("SIGKILL scenario preconditions failed")
        os.kill(int(killed["supervisor_pid"]), signal.SIGKILL)
        killed["supervisor_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, str(killed["supervisor_unit"])), 15
        )
        killed["worker_unit_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, str(killed["worker_unit"])), 15
        )
        killed["worker_gone"] = wait_gone(int(killed["worker_pid"]))
        killed["detached_child_gone"] = wait_gone(int(killed["child_pid"]))
        active_units.discard(str(killed["worker_unit"]))
        active_units.discard(str(killed["supervisor_unit"]))
        if not all(
            killed[key]
            for key in (
                "supervisor_inactive",
                "worker_unit_inactive",
                "worker_gone",
                "detached_child_gone",
            )
        ):
            raise RuntimeError("SIGKILL of supervisor did not remove the worker cgroup")

        worker_kill = start_pair("worker-kill")
        report["worker_sigkill"] = worker_kill
        if not all(worker_kill["checks"].values()):
            raise RuntimeError("worker-kill scenario preconditions failed")
        os.kill(int(worker_kill["worker_pid"]), signal.SIGKILL)
        worker_kill["worker_unit_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, str(worker_kill["worker_unit"])), 15
        )
        worker_kill["worker_gone"] = wait_gone(int(worker_kill["worker_pid"]))
        worker_kill["detached_child_gone"] = wait_gone(int(worker_kill["child_pid"]))
        worker_kill["supervisor_remained_active"] = (
            properties(systemctl, str(worker_kill["supervisor_unit"])).get("ActiveState")
            == "active"
        )
        if not all(
            worker_kill[key]
            for key in (
                "worker_unit_inactive",
                "worker_gone",
                "detached_child_gone",
                "supervisor_remained_active",
            )
        ):
            raise RuntimeError("SIGKILL of worker did not clean its cgroup independently")
        stop_pair(worker_kill)

        report["status"] = "AVAILABLE"
        report["reason"] = (
            "BindsTo+After stopped worker units on normal supervisor stop and SIGKILL; "
            "KillMode=control-group removed detached descendants; exec preserved MainPID"
        )
        preserve_diagnostics = False
        return emit(report, 0)

    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as error:
        report["reason"] = f"{type(error).__name__}: {error}"
        return emit(report, 1)
    finally:
        for unit in sorted(active_units, reverse=True):
            run([systemctl, "--user", "stop", unit], timeout=15)
        if preserve_diagnostics:
            report["diagnostic_directory"] = str(root)
            print(f"Diagnostic files retained at: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
