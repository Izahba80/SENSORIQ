"""Runtime probe for a detached descendant inside a real systemd worker cgroup.

A real worker executes the existing ignore_cancel task, which starts a child in a new
POSIX session. Stopping only the worker's transient systemd unit must still remove the
child because systemd owns the complete worker cgroup.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from typing import cast

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.systemd_supervisor_launcher import SystemdSupervisorLauncher
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    stop_unit_and_wait,
    wait_unit_terminated,
)

from sensoriq.execution import store


def _process_session_id(proc_root: Path, pid: int) -> int:
    """Read field 6 from /proc/<pid>/stat without splitting the parenthesized comm."""
    payload = (proc_root / str(pid) / "stat").read_text(encoding="ascii")
    closing_parenthesis = payload.rfind(")")
    if closing_parenthesis < 0:
        raise RuntimeError(f"/proc/{pid}/stat invalide")
    fields = payload[closing_parenthesis + 1 :].strip().split()
    if len(fields) <= 3:
        raise RuntimeError(f"/proc/{pid}/stat incomplet")
    try:
        session_id = int(fields[3], 10)
    except ValueError as error:
        raise RuntimeError(f"session ID invalide pour PID {pid}") from error
    if session_id <= 1:
        raise RuntimeError(f"session ID invalide pour PID {pid}")
    return session_id


def validate_descendant_identity(
    *,
    worker_pid: int,
    child_pid: int,
    worker_session_id: int,
    child_session_id: int,
    worker_cgroup: str,
    child_cgroup: str,
) -> dict[str, object]:
    """Require a new child session while preserving the worker's systemd cgroup."""
    if type(worker_pid) is not int or worker_pid <= 1:
        raise RuntimeError("PID worker invalide")
    if type(child_pid) is not int or child_pid <= 1 or child_pid == worker_pid:
        raise RuntimeError("PID descendant invalide")
    if child_session_id != child_pid or child_session_id == worker_session_id:
        raise RuntimeError("le descendant n'est pas isolé dans une nouvelle session")
    if not worker_cgroup or child_cgroup != worker_cgroup:
        raise RuntimeError("le descendant ne partage pas le cgroup systemd du worker")
    return {
        "worker_pid": worker_pid,
        "child_pid": child_pid,
        "worker_session_id": worker_session_id,
        "child_session_id": child_session_id,
        "child_is_session_leader": True,
        "same_systemd_cgroup": True,
        "control_group": worker_cgroup,
    }


def _wait_for_pid_file(path: Path, *, timeout: float) -> dict[str, object]:
    """Wait for a complete task-created PID record."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except (FileNotFoundError, json.JSONDecodeError, OSError) as error:
            last_error = error
        time.sleep(0.05)
    raise TimeoutError(f"le worker n'a pas publié ses PID avant {timeout:.1f}s") from last_error


def main() -> int:
    """Prove systemd stops a new-session child together with its real worker."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generation": {},
        "detached_descendant": {},
        "worker_stop": {},
        "daemon_shutdown": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_WORKER_DESCENDANT_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None or os.name != "posix":
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_WORKER_DESCENDANT_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-worker-descendant-"))
    os.chmod(temporary_root, 0o700)
    cgroup_root = Path("/sys/fs/cgroup")
    proc_root = Path("/proc")
    launcher = SystemdSupervisorLauncher(
        systemctl=systemctl,
        startup_timeout_s=25.0,
        shutdown_timeout_s=20.0,
        command_timeout_s=8.0,
        retain_exit_metadata=True,
    )
    active_units: dict[str, str] = {}
    exit_code = 1

    try:
        memory_max_bytes = 512 * 1024 * 1024
        handle, generation = runtime_probe._start_generation(
            label="worker-descendant",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=memory_max_bytes,
        )
        worker = generation.worker
        active_units[worker.unit_name] = worker.control_group
        database = temporary_root / "worker-descendant.sqlite"
        workdir = temporary_root / "worker-descendant-work"
        pid_file = workdir / "detached-child-pids.json"

        connection = store.connect(database, synchronous="NORMAL")
        try:
            execution_id = store.enqueue(
                connection,
                "ignore_cancel",
                {
                    "spawn_child": True,
                    "detach_child": True,
                    "pid_file": str(pid_file),
                    "seconds": 600,
                },
            )
        finally:
            connection.close()

        pid_record = _wait_for_pid_file(pid_file, timeout=20.0)
        worker_pid = pid_record.get("worker")
        child_pid = pid_record.get("child")
        if type(worker_pid) is not int or worker_pid != worker.pid:
            raise RuntimeError("le PID du worker écrit par la tâche ne correspond pas à systemd")
        if type(child_pid) is not int or child_pid <= 1:
            raise RuntimeError("la tâche n'a pas publié un PID descendant valide")

        child_start_time = runtime_probe._process_start_time(proc_root, child_pid)
        if child_start_time is None:
            raise RuntimeError("le descendant a disparu avant la vérification")
        worker_session_id = _process_session_id(proc_root, worker.pid)
        child_session_id = _process_session_id(proc_root, child_pid)
        worker_cgroup = runtime_probe._process_cgroup(proc_root, worker.pid)
        child_cgroup = runtime_probe._process_cgroup(proc_root, child_pid)
        if not worker_cgroup or not child_cgroup:
            raise RuntimeError("cgroup v2 du worker ou du descendant introuvable")
        descendant_identity = validate_descendant_identity(
            worker_pid=worker.pid,
            child_pid=child_pid,
            worker_session_id=worker_session_id,
            child_session_id=child_session_id,
            worker_cgroup=worker_cgroup,
            child_cgroup=child_cgroup,
        )
        if worker_cgroup != worker.control_group:
            raise RuntimeError("le worker n'appartient pas au cgroup systemd annoncé")
        process_count_before_stop = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
        )
        if process_count_before_stop is None or process_count_before_stop < 2:
            raise RuntimeError(
                "le cgroup worker ne contient pas simultanément le worker et son descendant"
            )

        report["generation"] = asdict(generation)
        report["detached_descendant"] = {
            "execution_id": execution_id,
            **descendant_identity,
            "processes_in_worker_cgroup_before_stop": process_count_before_stop,
        }

        stopped = runtime_probe._require_result(
            handle.call(
                "kill_worker",
                {
                    "worker_uuid": worker.worker_uuid,
                    "reason": "runtime_probe_detached_descendant",
                },
            ),
            "kill_worker",
        )
        if (
            stopped.get("worker_uuid") != worker.worker_uuid
            or stopped.get("alive") is not False
            or stopped.get("killed") is not True
        ):
            raise RuntimeError("kill_worker n'a pas confirmé l'arrêt du worker")

        worker_unit_after_stop = wait_unit_terminated(
            systemctl=systemctl,
            unit_name=worker.unit_name,
            expected_control_group=worker.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        worker_gone = runtime_probe._wait_process_exit(
            proc_root,
            worker.pid,
            worker.start_time_ticks,
            5.0,
        )
        child_gone = runtime_probe._wait_process_exit(
            proc_root,
            child_pid,
            child_start_time,
            10.0,
        )
        worker_cgroup_after_stop = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
        )
        if (
            worker_gone is not True
            or child_gone is not True
            or worker_unit_after_stop.main_pid != 0
            or worker_cgroup_after_stop != 0
        ):
            raise RuntimeError(
                "l'arrêt de l'unité worker a laissé un processus descendant ou un cgroup non vide"
            )
        active_units.pop(worker.unit_name, None)

        ping = runtime_probe._require_result(handle.call("ping"), "ping")
        if ping != {"ok": True, "generation_id": generation.generation_id}:
            raise RuntimeError("l'arrêt du worker a interrompu le daemon Supervisor")
        status = runtime_probe._require_result(handle.call("status"), "status")
        if (
            status.get("worker_count") != 1
            or status.get("alive_worker_count") != 0
            or status.get("monitor_failed") is not False
        ):
            raise RuntimeError("status inattendu après l'arrêt du worker et du descendant")
        report["worker_stop"] = {
            "rpc_result": stopped,
            "worker_unit_after_stop": asdict(worker_unit_after_stop),
            "worker_gone": worker_gone,
            "detached_descendant_gone": child_gone,
            "worker_cgroup_processes_after_stop": worker_cgroup_after_stop,
            "daemon_ping_after_worker_stop": ping,
            "daemon_status_after_worker_stop": status,
        }

        shutdown = runtime_probe._require_result(handle.call("shutdown"), "shutdown")
        if shutdown != {"accepted": True, "generation_id": generation.generation_id}:
            raise RuntimeError("réponse shutdown du daemon Supervisor inattendue")
        daemon_exit = runtime_probe._wait_unit_exited(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        runtime_probe._require_unit_exit_state(
            daemon_exit,
            scenario="arrêt normal du daemon après nettoyage du descendant worker",
            expected_result="success",
            expected_exec_main_code=1,
            expected_exec_main_status=0,
        )
        stop_unit_and_wait(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            stop_timeout=20.0,
            wait_timeout=20.0,
        )
        daemon_unit_after_stop = wait_unit_terminated(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        daemon_gone = runtime_probe._wait_process_exit(
            proc_root,
            generation.supervisor_pid,
            generation.supervisor_start_time_ticks,
            5.0,
        )
        daemon_cgroup_processes = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, generation.control_group)
        )
        if daemon_gone is not True or daemon_unit_after_stop.main_pid != 0:
            raise RuntimeError("le daemon Supervisor n'a pas disparu après shutdown")
        if daemon_cgroup_processes != 0:
            raise RuntimeError("le cgroup du daemon n'est pas vide après shutdown")
        active_units.pop(handle.unit_name, None)
        report["daemon_shutdown"] = {
            "daemon_exit": asdict(daemon_exit),
            "daemon_unit_after_stop": asdict(daemon_unit_after_stop),
            "daemon_gone": daemon_gone,
            "daemon_cgroup_processes": daemon_cgroup_processes,
        }
        report["result"] = "success"
        exit_code = 0
    except Exception as error:
        report["result"] = "failure"
        report["reason"] = f"{type(error).__name__}: {error}"
    finally:
        cleanup_errors = cast(list[str], report["cleanup_errors"])
        remaining_units = sorted(
            active_units.items(),
            key=lambda item: (item[0].startswith("sensoriq-supervisor-"), item[0]),
        )
        for unit_name, control_group in remaining_units:
            try:
                stop_unit_and_wait(
                    systemctl=systemctl,
                    unit_name=unit_name,
                    expected_control_group=control_group,
                    cgroup_root=cgroup_root,
                    stop_timeout=20.0,
                    wait_timeout=20.0,
                )
                active_units.pop(unit_name, None)
            except Exception as error:
                cleanup_errors.append(f"{unit_name}: {type(error).__name__}: {error}")
        if exit_code == 0 and not active_units and not cleanup_errors:
            shutil.rmtree(temporary_root, ignore_errors=True)
        else:
            report["diagnostic_directory"] = str(temporary_root)

    print("SYSTEMD_SUPERVISOR_WORKER_DESCENDANT_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
