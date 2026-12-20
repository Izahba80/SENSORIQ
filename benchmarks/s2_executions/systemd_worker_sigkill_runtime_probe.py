"""Runtime probe for worker SIGKILL isolation and normal supervisor shutdown.

Run on Linux with a working systemd user manager and cgroup v2. All units and
files are uniquely named and temporary; no system-wide configuration is changed.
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

from benchmarks.s2_executions.readiness_transport import UnixReadinessServer
from benchmarks.s2_executions.systemd_controller import SystemdWorkerController

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024


def run(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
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


def unit_state(systemctl: str, unit: str) -> str:
    result = run(
        [
            systemctl,
            "--user",
            "show",
            unit,
            "--no-pager",
            "--property=ActiveState",
        ]
    )
    if result.returncode != 0:
        return "unknown"
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator and name == "ActiveState":
            return value.strip()
    return "unknown"


def unit_inactive(systemctl: str, unit: str) -> bool:
    return unit_state(systemctl, unit) in {"inactive", "failed"}


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_WORKER_SIGKILL_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "supervisor_started": False,
        "worker_a_started": False,
        "worker_b_started": False,
        "worker_a_readiness_authenticated": False,
        "worker_b_readiness_authenticated": False,
        "generation_two_readiness_authenticated": False,
        "worker_a_sigkill_sent": False,
        "worker_a_unit_inactive": False,
        "worker_a_child_gone": False,
        "worker_b_survived_worker_a_sigkill": False,
        "generation_two_started": False,
        "generation_two_has_distinct_cgroup": False,
        "generation_two_stopped": False,
        "supervisor_stopped_normally": False,
        "worker_b_stopped_with_supervisor": False,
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
    suffix = f"{os.getpid()}-{uuid.uuid4().hex[:10]}"
    supervisor_unit = f"sensoriq-sigkill-supervisor-{suffix}.service"
    worker_a_unit = f"sensoriq-sigkill-worker-a-{suffix}.service"
    worker_b_unit = f"sensoriq-sigkill-worker-b-{suffix}.service"
    worker_a2_unit = f"sensoriq-sigkill-worker-a2-{suffix}.service"
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-sigkill-probe-"))
    supervisor_script = root / "supervisor.py"
    supervisor_marker = root / "supervisor.pid"
    worker_script = root / "worker.py"
    marker_a = root / "worker-a.json"
    marker_b = root / "worker-b.json"
    marker_a2 = root / "worker-a2.json"
    config_a = root / "worker-a.config.json"
    config_b = root / "worker-b.config.json"
    config_a2 = root / "worker-a2.config.json"
    active_units: list[str] = []
    preserve_diagnostics = True

    supervisor_script.write_text(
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
    worker_script.write_text(
        textwrap.dedent(
            """
            import json
            import os
            import subprocess
            import sys
            import time
            from pathlib import Path

            config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
            sys.path.insert(0, config["project_root"])

            from benchmarks.s2_executions.readiness import ReadinessMessage, encode_message
            from benchmarks.s2_executions.readiness_transport import send_readiness

            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(300)"],
                start_new_session=True,
            )
            payload = encode_message(
                ReadinessMessage(
                    instance_id=config["instance_id"],
                    token=config["token"],
                    worker_pid=os.getpid(),
                    worker_unit=config["worker_unit"],
                )
            )
            send_readiness(config["socket_path"], payload, timeout=10)
            Path(config["marker"]).write_text(
                json.dumps({"worker_pid": os.getpid(), "child_pid": child.pid}),
                encoding="utf-8",
            )
            while True:
                time.sleep(1)
            """
        ),
        encoding="utf-8",
    )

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
                str(supervisor_script),
                str(supervisor_marker),
            ]
        )
        if started.returncode != 0:
            raise RuntimeError("cannot start test supervisor: " + started.stderr.strip())
        active_units.append(supervisor_unit)
        if not wait_until(supervisor_marker.exists, 15):
            raise RuntimeError("test supervisor did not publish its PID")
        supervisor_pid = int(supervisor_marker.read_text(encoding="utf-8"))
        if not process_alive(supervisor_pid):
            raise RuntimeError("test supervisor process is not alive")
        report["supervisor_started"] = True
        report["supervisor_unit"] = supervisor_unit
        report["supervisor_pid"] = supervisor_pid

        controller = SystemdWorkerController()

        def start_probe_worker(
            unit_name: str,
            config_path: pathlib.Path,
            marker_path: pathlib.Path,
        ):
            instance_id = f"attempt-{unit_name}-{uuid.uuid4().hex}"
            readiness_token = uuid.uuid4().hex
            with UnixReadinessServer(timeout=10) as readiness_server:
                config_path.write_text(
                    json.dumps(
                        {
                            "project_root": str(pathlib.Path.cwd()),
                            "instance_id": instance_id,
                            "token": readiness_token,
                            "worker_unit": unit_name,
                            "socket_path": str(readiness_server.socket_path),
                            "marker": str(marker_path),
                        }
                    ),
                    encoding="utf-8",
                )
                return controller.start_worker(
                    unit_name=unit_name,
                    supervisor_unit=supervisor_unit,
                    command=(sys.executable, str(worker_script), str(config_path)),
                    memory_max_bytes=MEMORY_LIMIT_BYTES,
                    readiness_server=readiness_server,
                    expected_instance_id=instance_id,
                    expected_token=readiness_token,
                )

        worker_a = start_probe_worker(worker_a_unit, config_a, marker_a)
        active_units.append(worker_a_unit)
        report["worker_a_started"] = True
        report["worker_a_readiness_authenticated"] = True
        worker_b = start_probe_worker(worker_b_unit, config_b, marker_b)
        active_units.append(worker_b_unit)
        report["worker_b_started"] = True
        report["worker_b_readiness_authenticated"] = True

        if not wait_until(lambda: marker_a.exists() and marker_b.exists(), 15):
            raise RuntimeError("workers did not publish their PID markers")
        data_a = json.loads(marker_a.read_text(encoding="utf-8"))
        data_b = json.loads(marker_b.read_text(encoding="utf-8"))
        worker_a_pid = int(data_a["worker_pid"])
        child_a_pid = int(data_a["child_pid"])
        worker_b_pid = int(data_b["worker_pid"])
        child_b_pid = int(data_b["child_pid"])
        if not (
            worker_a.pid == worker_a_pid
            and worker_b.pid == worker_b_pid
            and worker_a.contains(child_a_pid)
            and worker_b.contains(child_b_pid)
            and worker_a.control_group != worker_b.control_group
        ):
            raise RuntimeError("worker identity or cgroup isolation check failed")

        os.kill(worker_a_pid, signal.SIGKILL)
        report["worker_a_sigkill_sent"] = True
        report["worker_a_unit_inactive"] = wait_until(
            lambda: unit_inactive(systemctl, worker_a_unit),
            15,
        )
        report["worker_a_gone"] = wait_until(lambda: not process_alive(worker_a_pid), 15)
        report["worker_a_child_gone"] = wait_until(
            lambda: not process_alive(child_a_pid),
            15,
        )
        report["worker_b_survived_worker_a_sigkill"] = (
            worker_b.alive() and process_alive(worker_b_pid) and process_alive(child_b_pid)
        )
        active_units.remove(worker_a_unit)
        if not all(
            report[key] is True
            for key in (
                "worker_a_unit_inactive",
                "worker_a_gone",
                "worker_a_child_gone",
                "worker_b_survived_worker_a_sigkill",
            )
        ):
            raise RuntimeError("worker SIGKILL did not preserve isolation")

        generation_two = start_probe_worker(worker_a2_unit, config_a2, marker_a2)
        active_units.append(worker_a2_unit)
        report["generation_two_started"] = True
        report["generation_two_readiness_authenticated"] = True
        report["generation_two_has_distinct_cgroup"] = (
            generation_two.control_group != worker_a.control_group
            and generation_two.control_group != worker_b.control_group
        )
        if not wait_until(marker_a2.exists, 15):
            raise RuntimeError("second worker generation did not publish its PID")
        data_a2 = json.loads(marker_a2.read_text(encoding="utf-8"))
        generation_two_pid = int(data_a2["worker_pid"])
        generation_two_child_pid = int(data_a2["child_pid"])
        if not (
            generation_two.pid == generation_two_pid
            and generation_two.contains(generation_two_child_pid)
            and report["generation_two_has_distinct_cgroup"] is True
        ):
            raise RuntimeError("second generation identity or cgroup check failed")
        generation_two.terminate()
        generation_two.wait(timeout=15)
        report["generation_two_stopped"] = wait_until(
            lambda: (
                unit_inactive(systemctl, worker_a2_unit)
                and not process_alive(generation_two_pid)
                and not process_alive(generation_two_child_pid)
            ),
            15,
        )
        active_units.remove(worker_a2_unit)
        if report["generation_two_stopped"] is not True:
            raise RuntimeError("second generation did not stop cleanly")

        stopped = run([systemctl, "--user", "stop", supervisor_unit], timeout=20)
        if stopped.returncode != 0:
            raise RuntimeError("normal supervisor stop failed: " + stopped.stderr.strip())
        report["supervisor_stopped_normally"] = wait_until(
            lambda: unit_inactive(systemctl, supervisor_unit) and not process_alive(supervisor_pid),
            15,
        )
        report["worker_b_stopped_with_supervisor"] = wait_until(
            lambda: unit_inactive(systemctl, worker_b_unit) and not process_alive(worker_b_pid),
            15,
        )
        report["worker_b_child_gone"] = wait_until(
            lambda: not process_alive(child_b_pid),
            15,
        )
        active_units.remove(worker_b_unit)
        active_units.remove(supervisor_unit)

        required = (
            "supervisor_started",
            "worker_a_started",
            "worker_b_started",
            "worker_a_readiness_authenticated",
            "worker_b_readiness_authenticated",
            "generation_two_readiness_authenticated",
            "worker_a_sigkill_sent",
            "worker_a_unit_inactive",
            "worker_a_gone",
            "worker_a_child_gone",
            "worker_b_survived_worker_a_sigkill",
            "generation_two_started",
            "generation_two_has_distinct_cgroup",
            "generation_two_stopped",
            "supervisor_stopped_normally",
            "worker_b_stopped_with_supervisor",
            "worker_b_child_gone",
        )
        if all(report.get(key) is True for key in required):
            report["status"] = "AVAILABLE"
            report["reason"] = (
                "SIGKILL of worker A removed its child without affecting worker B; "
                "a distinct second generation ran and stopped; normal supervisor stop "
                "removed worker B and its child"
            )
            preserve_diagnostics = False
            return emit(report, 0)
        raise RuntimeError("one or more worker isolation checks failed")
    except (
        OSError,
        RuntimeError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
    ) as error:
        report["reason"] = f"{type(error).__name__}: {error}"
        return emit(report, 1)
    finally:
        for unit in reversed(active_units):
            run([systemctl, "--user", "stop", unit], timeout=15)
        if preserve_diagnostics:
            report["diagnostic_directory"] = str(root)
            print(f"Diagnostic files retained at: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
