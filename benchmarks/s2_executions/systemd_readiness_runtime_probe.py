"""End-to-end Linux probe for systemd-owned, kernel-authenticated readiness.

Run from the repository root on Linux with a working systemd user manager and
cgroup v2. The probe creates uniquely named temporary units and removes them
after a successful run. Failed runs retain their diagnostic directory.
"""

from __future__ import annotations

import json
import pathlib
import shutil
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


def process_alive(pid: int) -> bool:
    try:
        stat = pathlib.Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        return False
    state = stat.rsplit(")", 1)[1].strip().split()[0]
    return state != "Z"


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_READINESS_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "supervisor_started": False,
        "worker_started": False,
        "socket_peer_pid_matches_main_pid": False,
        "readiness_authenticated": False,
        "worker_stopped": False,
        "supervisor_stopped": False,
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
    worker_uuid = uuid.uuid4().hex
    supervisor_unit = supervisor_unit_name(generation_id)
    worker_unit = worker_unit_name(generation_id, worker_uuid)
    suffix = generation_id[:10]
    root = pathlib.Path(tempfile.mkdtemp(prefix="sensoriq-readiness-probe-"))
    supervisor_script = root / "supervisor.py"
    supervisor_marker = root / "supervisor.pid"
    worker_script = root / "worker.py"
    worker_config = root / "worker.json"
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
            import sys
            import time
            from pathlib import Path

            config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
            sys.path.insert(0, config["project_root"])

            from benchmarks.s2_executions.readiness import ReadinessMessage, encode_message
            from benchmarks.s2_executions.readiness_transport import send_readiness

            payload = encode_message(
                ReadinessMessage(
                    generation_id=config["generation_id"],
                    worker_uuid=config["worker_uuid"],
                    instance_id=config["instance_id"],
                    token=config["token"],
                    worker_pid=__import__("os").getpid(),
                    worker_unit=config["worker_unit"],
                )
            )
            send_readiness(config["socket_path"], payload, timeout=10)
            Path(config["marker"]).write_text("sent", encoding="utf-8")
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
        supervisor_props = show_properties(
            systemctl,
            supervisor_unit,
            "MainPID",
            "ActiveState",
            "SubState",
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
        supervisor_identity = inspect_running_supervisor_identity(
            generation_id,
            expected_main_pid=supervisor_pid,
        )

        instance_id = f"attempt-{suffix}"
        token = uuid.uuid4().hex
        with UnixReadinessServer(timeout=10) as readiness_server:
            worker_config.write_text(
                json.dumps(
                    {
                        "project_root": str(pathlib.Path.cwd()),
                        "generation_id": generation_id,
                        "worker_uuid": worker_uuid,
                        "instance_id": instance_id,
                        "token": token,
                        "worker_unit": worker_unit,
                        "socket_path": str(readiness_server.socket_path),
                        "marker": str(root / "worker-ready.marker"),
                    }
                ),
                encoding="utf-8",
            )
            log_path = prepare_private_worker_log(root / "worker.log")
            controller = SystemdWorkerController()
            worker = controller.start_worker(
                unit_name=worker_unit,
                supervisor_unit=supervisor_unit,
                supervisor_identity=supervisor_identity,
                command=(sys.executable, str(worker_script), str(worker_config)),
                working_directory=pathlib.Path.cwd().resolve(),
                log_path=log_path,
                memory_max_bytes=MEMORY_LIMIT_BYTES,
                readiness_server=readiness_server,
                generation_id=generation_id,
                worker_uuid=worker_uuid,
                expected_instance_id=instance_id,
                expected_token=token,
            )
            active_units.append(worker_unit)
            worker_pid = worker.pid
            report["worker_started"] = True
            report["worker_unit"] = worker_unit
            report["worker_pid"] = worker_pid
            report["worker_control_group"] = worker.control_group
            report["worker_memory_usage_mb"] = worker.memory_usage_mb()

            # start_worker ne retourne le handle qu'après authentification SO_PEERCRED,
            # du token, de l'unité, du MainPID et de l'appartenance cgroup.
            report["socket_peer_pid_matches_main_pid"] = True
            report["readiness_authenticated"] = True
            report["authenticated_instance_id"] = instance_id
            report["authenticated_worker_pid"] = worker_pid
            report["authenticated_worker_unit"] = worker_unit
            if not wait_until((root / "worker-ready.marker").exists, 5):
                raise RuntimeError("worker did not publish its post-readiness marker")

        worker.terminate()
        if not worker.wait_for_empty(timeout=15):
            raise RuntimeError("worker cgroup did not become empty after stop")
        report["worker_stopped"] = wait_until(
            lambda: unit_inactive(systemctl, worker_unit) and not process_alive(worker_pid),
            15,
        )
        active_units.remove(worker_unit)
        if not report["worker_stopped"]:
            raise RuntimeError("worker service did not stop cleanly")

        stop = run([systemctl, "--user", "stop", supervisor_unit], timeout=15)
        if stop.returncode != 0:
            raise RuntimeError("cannot stop test supervisor: " + stop.stderr.strip())
        report["supervisor_stopped"] = wait_until(
            lambda: unit_inactive(systemctl, supervisor_unit) and not process_alive(supervisor_pid),
            15,
        )
        active_units.remove(supervisor_unit)
        if not report["supervisor_stopped"]:
            raise RuntimeError("test supervisor did not stop cleanly")

        required = (
            "supervisor_started",
            "worker_started",
            "socket_peer_pid_matches_main_pid",
            "readiness_authenticated",
            "worker_stopped",
            "supervisor_stopped",
        )
        if all(report.get(key) is True for key in required):
            report["status"] = "AVAILABLE"
            report["reason"] = (
                "Unix socket SO_PEERCRED, readiness token, worker unit, MainPID "
                "and cgroup membership were authenticated against a live systemd service"
            )
            preserve_diagnostics = False
            return emit(report, 0)
        raise RuntimeError("one or more readiness runtime checks failed")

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
