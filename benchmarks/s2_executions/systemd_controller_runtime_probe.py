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

from benchmarks.s2_executions.readiness_transport import UnixReadinessServer
from benchmarks.s2_executions.supervisor_identity import (
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_controller import SystemdWorkerController
from benchmarks.s2_executions.systemd_runtime_probe_utils import (
    inspect_running_supervisor_identity,
    prepare_private_worker_log,
)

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


def unit_inactive(systemctl: str, unit: str) -> bool:
    try:
        state = show_properties(systemctl, unit, "ActiveState")["ActiveState"]
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False
    return state in {"inactive", "failed"}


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
        "worker_a_readiness_authenticated": False,
        "worker_b_readiness_authenticated": False,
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
    generation_id = uuid.uuid4().hex
    worker_a_uuid = uuid.uuid4().hex
    worker_b_uuid = uuid.uuid4().hex
    supervisor_unit = supervisor_unit_name(generation_id)
    worker_a_unit = worker_unit_name(generation_id, worker_a_uuid)
    worker_b_unit = worker_unit_name(generation_id, worker_b_uuid)
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-controller-probe-"))
    supervisor_file = root / "supervisor.py"
    worker_file = root / "worker.py"
    supervisor_marker = root / "supervisor.json"
    worker_a_marker = root / "worker-a.json"
    worker_b_marker = root / "worker-b.json"
    worker_a_config = root / "worker-a.json.config"
    worker_b_config = root / "worker-b.json.config"
    preserve_diagnostics = True
    active_units: list[str] = []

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
                    generation_id=config["generation_id"],
                    worker_uuid=config["worker_uuid"],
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
                str(supervisor_file),
                str(supervisor_marker),
            ]
        )
        if started.returncode != 0:
            raise RuntimeError("cannot start test supervisor: " + started.stderr.strip())
        active_units.append(supervisor_unit)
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
        supervisor_identity = inspect_running_supervisor_identity(
            generation_id,
            expected_main_pid=supervisor_pid,
        )

        controller = SystemdWorkerController()

        def start_probe_worker(
            unit_name: str,
            config_path: pathlib.Path,
            marker_path: pathlib.Path,
        ):
            worker_uuid = worker_a_uuid if unit_name == worker_a_unit else worker_b_uuid
            instance_id = f"attempt-{unit_name}-{uuid.uuid4().hex}"
            readiness_token = uuid.uuid4().hex
            with UnixReadinessServer(timeout=10) as readiness_server:
                config_path.write_text(
                    json.dumps(
                        {
                            "project_root": str(pathlib.Path.cwd()),
                            "generation_id": generation_id,
                            "worker_uuid": worker_uuid,
                            "instance_id": instance_id,
                            "token": readiness_token,
                            "worker_unit": unit_name,
                            "socket_path": str(readiness_server.socket_path),
                            "marker": str(marker_path),
                        }
                    ),
                    encoding="utf-8",
                )
                log_path = prepare_private_worker_log(root / f"worker-{worker_uuid}.log")
                return controller.start_worker(
                    unit_name=unit_name,
                    supervisor_unit=supervisor_unit,
                    supervisor_identity=supervisor_identity,
                    command=(sys.executable, str(worker_file), str(config_path)),
                    working_directory=pathlib.Path.cwd().resolve(),
                    log_path=log_path,
                    memory_max_bytes=MEMORY_LIMIT_BYTES,
                    readiness_server=readiness_server,
                    generation_id=generation_id,
                    worker_uuid=worker_uuid,
                    expected_instance_id=instance_id,
                    expected_token=readiness_token,
                )

        worker_a = start_probe_worker(worker_a_unit, worker_a_config, worker_a_marker)
        active_units.append(worker_a_unit)
        report["worker_a_started"] = True
        report["worker_a_readiness_authenticated"] = True
        worker_b = start_probe_worker(worker_b_unit, worker_b_config, worker_b_marker)
        active_units.append(worker_b_unit)
        report["worker_b_started"] = True
        report["worker_b_readiness_authenticated"] = True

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
        if not worker_a.wait_for_empty(timeout=15):
            raise RuntimeError("worker A cgroup did not become empty after stop")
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
        if not worker_b.wait_for_empty(timeout=15):
            raise RuntimeError("worker B cgroup did not become empty after supervisor stop")
        report["worker_b_gone"] = wait_until(
            lambda: not process_alive(worker_b_pid),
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
            "worker_a_stopped_independently",
            "worker_b_survived_worker_a_stop",
            "supervisor_sigkill_sent",
            "supervisor_inactive_after_sigkill",
            "worker_b_stopped_after_supervisor_sigkill",
            "worker_a_gone",
            "worker_a_child_gone",
            "worker_b_gone",
            "worker_b_child_gone",
        )
        if all(report.get(key) is True for key in required):
            report["status"] = "AVAILABLE"
            report["reason"] = (
                "two worker services were isolated; stopping one preserved the other; "
                "SIGKILL of the supervisor removed the remaining worker and child"
            )
            preserve_diagnostics = False
            return emit(report, 0)

        raise RuntimeError("one or more systemd worker controller checks failed")

    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as error:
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
