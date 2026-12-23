"""Runtime probe for real systemd MemoryMax enforcement via cgroup v2.

Run on Linux with a working systemd user manager and cgroup v2. The probe
creates uniquely named temporary units and never changes system-wide settings.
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
    inspect_supervisor_identity,
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_controller import SystemdWorkerController

MEMORY_LIMIT_BYTES = 64 * 1024 * 1024
MEMORY_ALLOCATION_BYTES = 128 * 1024 * 1024


def run(args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    """Run a probe-owned command with a bounded timeout."""
    return subprocess.run(  # noqa: S603
        args,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def unit_properties(systemctl: str, unit: str) -> dict[str, str]:
    result = run(
        [
            systemctl,
            "--user",
            "show",
            unit,
            "--no-pager",
            "--property=ActiveState",
            "--property=Result",
            "--property=ExecMainStatus",
            "--property=MemoryMax",
            "--property=MemorySwapMax",
            "--property=ControlGroup",
        ]
    )
    if result.returncode != 0:
        return {}
    values: dict[str, str] = {}
    for line in result.stdout.splitlines():
        name, separator, value = line.partition("=")
        if separator:
            values[name] = value.strip()
    return values


def read_memory_events(path: pathlib.Path) -> dict[str, int]:
    values: dict[str, int] = {}
    try:
        lines = path.read_text(encoding="ascii").splitlines()
    except OSError:
        return values
    for line in lines:
        name, separator, value = line.partition(" ")
        if separator:
            try:
                values[name] = int(value)
            except ValueError:
                continue
    return values


def memory_limit_termination_confirmed(
    baseline: dict[str, int],
    final: dict[str, int],
    terminal: dict[str, str],
) -> bool:
    """Require systemd OOM confirmation plus cgroup or allocation-barrier evidence."""
    oom_event = final.get("oom", 0) > baseline.get("oom", 0)
    oom_kill_event = final.get("oom_kill", 0) > baseline.get("oom_kill", 0)
    systemd_oom_kill = (
        terminal.get("ActiveState") in {"inactive", "failed"}
        and terminal.get("Result") == "oom-kill"
    )
    allocation_interrupted = (
        terminal.get("allocation_started") == "true"
        and terminal.get("allocation_completed") == "false"
        and terminal.get("MemoryMax") == str(MEMORY_LIMIT_BYTES)
        and terminal.get("MemorySwapMax") == "0"
    )
    return systemd_oom_kill and (oom_event or oom_kill_event or allocation_interrupted)


def emit(report: dict[str, object], exit_code: int) -> int:
    print("SYSTEMD_MEMORY_MAX_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


def main() -> int:
    report: dict[str, object] = {
        "status": "NOT_AVAILABLE",
        "manager": "user",
        "supervisor_started": False,
        "worker_started": False,
        "readiness_authenticated": False,
        "memory_max_verified": False,
        "memory_swap_max_verified": False,
        "oom_event_observed": False,
        "oom_kill_observed": False,
        "systemd_oom_kill_confirmed": False,
        "worker_terminated_by_memory_limit": False,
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
    diagnostic_parent = pathlib.Path.home() / ".cache" / "sensoriq" / "diagnostics"
    diagnostic_parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        diagnostic_parent.chmod(0o700)
    root = pathlib.Path(
        tempfile.mkdtemp(prefix="sensoriq-memory-probe-", dir=diagnostic_parent)
    )
    if os.name == "posix":
        root.chmod(0o700)
    supervisor_script = root / "supervisor.py"
    supervisor_marker = root / "supervisor.pid"
    worker_script = root / "worker.py"
    worker_config = root / "worker.json"
    worker_marker = root / "worker-state"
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
            f"""
            import json
            import sys
            import time
            from pathlib import Path

            config = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
            sys.path.insert(0, config["project_root"])

            from benchmarks.s2_executions.readiness import ReadinessMessage, encode_message
            from benchmarks.s2_executions.readiness_transport import send_readiness

            marker = Path(config["marker"])
            allocation_trigger = Path(sys.argv[2])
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
            marker.write_text("ready", encoding="utf-8")
            while not allocation_trigger.exists():
                time.sleep(0.01)
            marker.write_text("allocation_started", encoding="utf-8")
            allocation = bytearray({MEMORY_ALLOCATION_BYTES})
            for offset in range(0, len(allocation), 4096):
                allocation[offset] = 1
            marker.write_text("allocation_completed", encoding="utf-8")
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
        deadline = time.monotonic() + 15
        while not supervisor_marker.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        if not supervisor_marker.exists():
            raise RuntimeError("test supervisor did not publish its PID")
        report["supervisor_started"] = True
        report["supervisor_unit"] = supervisor_unit
        report["supervisor_pid"] = int(supervisor_marker.read_text(encoding="utf-8"))

        controller = SystemdWorkerController()
        # Discover and verify the actual systemd MainPID/cgroup/UID/start time;
        # never synthesize a SupervisorIdentity from the marker PID.
        supervisor_identity = inspect_supervisor_identity(generation_id)
        instance_id = f"memory-attempt-{suffix}"
        readiness_token = uuid.uuid4().hex
        with UnixReadinessServer(timeout=10) as readiness_server:
            worker_config.write_text(
                json.dumps(
                    {
                        "project_root": str(pathlib.Path.cwd()),
                        "generation_id": generation_id,
                        "worker_uuid": worker_uuid,
                        "instance_id": instance_id,
                        "token": readiness_token,
                        "worker_unit": worker_unit,
                        "socket_path": str(readiness_server.socket_path),
                        "marker": str(worker_marker),
                    }
                ),
                encoding="utf-8",
            )
            log_path = root / "worker.log"
            log_fd = os.open(log_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                if os.name == "posix":
                    os.fchmod(log_fd, 0o600)
            finally:
                os.close(log_fd)

            worker = controller.start_worker(
                unit_name=worker_unit,
                supervisor_unit=supervisor_unit,
                supervisor_identity=supervisor_identity,
                command=(
                    sys.executable,
                    str(worker_script),
                    str(worker_config),
                    str(root / "allocation.trigger"),
                ),
                working_directory=pathlib.Path.cwd(),
                log_path=log_path,
                memory_max_bytes=MEMORY_LIMIT_BYTES,
                readiness_server=readiness_server,
                generation_id=generation_id,
                worker_uuid=worker_uuid,
                expected_instance_id=instance_id,
                expected_token=readiness_token,
            )
        active_units.append(worker_unit)
        report["worker_started"] = True
        report["readiness_authenticated"] = True
        report["worker_unit"] = worker_unit
        report["worker_pid"] = worker.pid
        report["worker_control_group"] = worker.control_group

        ready_deadline = time.monotonic() + 15
        while time.monotonic() < ready_deadline:
            if (
                worker_marker.exists()
                and worker_marker.read_text(encoding="utf-8").strip() == "ready"
            ):
                break
            time.sleep(0.01)
        else:
            raise RuntimeError("worker did not reach the allocation barrier")

        cgroup_dir = pathlib.Path("/sys/fs/cgroup") / worker.control_group.lstrip("/")
        memory_max_path = cgroup_dir / "memory.max"
        memory_swap_max_path = cgroup_dir / "memory.swap.max"
        memory_events_path = cgroup_dir / "memory.events"
        memory_max = memory_max_path.read_text(encoding="ascii").strip()
        memory_swap_max = memory_swap_max_path.read_text(encoding="ascii").strip()
        if memory_max != str(MEMORY_LIMIT_BYTES):
            raise RuntimeError(f"unexpected memory.max: {memory_max}")
        if memory_swap_max != "0":
            raise RuntimeError(f"unexpected memory.swap.max: {memory_swap_max}")
        report["memory_max_bytes"] = int(memory_max)
        report["memory_max_verified"] = True
        report["memory_swap_max_bytes"] = int(memory_swap_max)
        report["memory_swap_max_verified"] = True
        baseline_events = read_memory_events(memory_events_path)
        report["memory_events_baseline"] = baseline_events

        # Release the worker only after both cgroup limits and baseline counters
        # have been captured; otherwise a fast OOM can remove the cgroup first.
        (root / "allocation.trigger").touch()

        deadline = time.monotonic() + 20
        latest_events = baseline_events
        while time.monotonic() < deadline:
            latest_events = read_memory_events(memory_events_path) or latest_events
            marker_value = (
                worker_marker.read_text(encoding="utf-8").strip() if worker_marker.exists() else ""
            )
            if latest_events.get("oom_kill", 0) > baseline_events.get("oom_kill", 0):
                report["oom_kill_observed"] = True
            if latest_events.get("oom", 0) > baseline_events.get("oom", 0):
                report["oom_event_observed"] = True
            if marker_value == "allocation_completed":
                report["allocation_completed_without_oom"] = True

            # cgroup counters can advance before systemd finalizes the unit
            # result. Keep polling until the unit reaches its terminal state.
            current_properties = unit_properties(systemctl, worker_unit)
            if (
                current_properties.get("ActiveState") in {"inactive", "failed"}
                and current_properties.get("Result") == "oom-kill"
            ):
                break
            time.sleep(0.05)

        latest_events = read_memory_events(memory_events_path) or latest_events
        report["memory_events_final"] = latest_events
        report["oom_event_observed"] = report["oom_event_observed"] or (
            latest_events.get("oom", 0) > baseline_events.get("oom", 0)
        )
        report["oom_kill_observed"] = report["oom_kill_observed"] or (
            latest_events.get("oom_kill", 0) > baseline_events.get("oom_kill", 0)
        )

        terminal = unit_properties(systemctl, worker_unit)
        final_marker = (
            worker_marker.read_text(encoding="utf-8").strip() if worker_marker.exists() else ""
        )
        terminal["allocation_started"] = str(
            final_marker in {"allocation_started", "allocation_completed"}
        ).lower()
        terminal["allocation_completed"] = str(final_marker == "allocation_completed").lower()
        report["allocation_interrupted_by_oom"] = (
            terminal["allocation_started"] == "true"
            and terminal["allocation_completed"] == "false"
            and terminal.get("Result") == "oom-kill"
        )
        report["worker_terminal_properties"] = terminal
        report["systemd_oom_kill_confirmed"] = (
            terminal.get("ActiveState") in {"inactive", "failed"}
            and terminal.get("Result") == "oom-kill"
        )
        report["worker_terminated_by_memory_limit"] = memory_limit_termination_confirmed(
            baseline_events,
            latest_events,
            terminal,
        )
        if not report["worker_terminated_by_memory_limit"]:
            raise RuntimeError(
                "MemoryMax did not produce a verified OOM kill; "
                f"events={latest_events}, unit={terminal}"
            )

        stopped = run([systemctl, "--user", "stop", supervisor_unit], timeout=20)
        if stopped.returncode != 0:
            raise RuntimeError("normal supervisor stop failed: " + stopped.stderr.strip())
        supervisor_state = unit_properties(systemctl, supervisor_unit)
        report["supervisor_stopped"] = supervisor_state.get("ActiveState") in {
            "inactive",
            "failed",
        }
        active_units.remove(worker_unit)
        active_units.remove(supervisor_unit)

        if report["supervisor_stopped"] is not True:
            raise RuntimeError("test supervisor did not stop cleanly")

        report["status"] = "AVAILABLE"
        report["reason"] = (
            "The worker was interrupted during the allocation under a verified 64 MiB "
            "memory limit with swap disabled, and systemd reported the worker unit as oom-kill"
        )
        preserve_diagnostics = False
        return emit(report, 0)
    except Exception as error:
        report["reason"] = f"{type(error).__name__}: {error}"
        for unit in reversed(active_units):
            run([systemctl, "--user", "stop", unit], timeout=15)
        active_units.clear()
        supervisor_state = unit_properties(systemctl, supervisor_unit)
        report["supervisor_stopped"] = supervisor_state.get("ActiveState") in {
            "inactive",
            "failed",
        }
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
