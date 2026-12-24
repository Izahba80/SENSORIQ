"""Runtime probe for multi-worker ownership through the real Supervisor daemon/RPC path.

The probe starts two real systemd workers in one generation, stops one through RPC,
proves the other remains alive, then verifies daemon shutdown removes the survivor.
It creates uniquely named temporary units and never changes system-wide settings.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import cast

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.systemd_supervisor_launcher import SystemdSupervisorLauncher
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    require_worker_alive,
    spawn_worker,
)


def main() -> int:
    """Run an individual-worker-stop and daemon-cleanup test with two real workers."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generation": {},
        "individual_worker_stop": {},
        "daemon_shutdown": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_MULTI_WORKER_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None:
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_MULTI_WORKER_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-multi-worker-"))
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
            label="multi-worker",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=memory_max_bytes,
        )
        first = generation.worker
        active_units[first.unit_name] = first.control_group
        second = spawn_worker(
            handle,
            label="runtime-probe-multi-worker-second",
            launcher=launcher,
            workdir=temporary_root / "multi-worker-work",
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            memory_max_bytes=memory_max_bytes,
        )
        active_units[second.unit_name] = second.control_group

        if first.worker_uuid == second.worker_uuid or first.control_group == second.control_group:
            raise RuntimeError("les deux workers ne possèdent pas des identités/cgroups distincts")
        initial_status = runtime_probe._require_result(handle.call("status"), "status")
        if initial_status.get("worker_count") != 2 or initial_status.get("alive_worker_count") != 2:
            raise RuntimeError(f"le daemon ne confirme pas deux workers actifs: {initial_status}")

        listed = runtime_probe._require_result(handle.call("list_workers"), "list_workers")
        listed_workers = listed.get("workers")
        if not isinstance(listed_workers, list) or len(listed_workers) != 2:
            raise RuntimeError("list_workers ne retourne pas exactement deux workers")
        listed_ids: set[str] = set()
        for item in listed_workers:
            if isinstance(item, dict):
                worker_uuid = item.get("worker_uuid")
                if isinstance(worker_uuid, str):
                    listed_ids.add(worker_uuid)
        if listed_ids != {first.worker_uuid, second.worker_uuid}:
            raise RuntimeError("list_workers ne retourne pas les deux identités attendues")

        stopped_dto = runtime_probe._require_result(
            handle.call(
                "kill_worker",
                {
                    "worker_uuid": first.worker_uuid,
                    "reason": "runtime_probe_multi_worker",
                },
            ),
            "kill_worker",
        )
        if (
            stopped_dto.get("worker_uuid") != first.worker_uuid
            or stopped_dto.get("alive") is not False
            or stopped_dto.get("killed") is not True
        ):
            raise RuntimeError("kill_worker n'a pas confirmé l'arrêt du premier worker")

        first_unit_state = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=first.unit_name,
            expected_control_group=first.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        first_gone = runtime_probe._wait_process_exit(
            proc_root,
            first.pid,
            first.start_time_ticks,
            5.0,
        )
        first_process_count = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, first.control_group)
        )
        if first_gone is not True or first_unit_state.main_pid != 0 or first_process_count != 0:
            raise RuntimeError("le premier worker n'a pas été arrêté et nettoyé intégralement")

        second_survival = require_worker_alive(
            second,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        status_after_individual_stop = runtime_probe._require_result(
            handle.call("status"),
            "status",
        )
        if (
            status_after_individual_stop.get("worker_count") != 2
            or status_after_individual_stop.get("alive_worker_count") != 1
        ):
            raise RuntimeError(
                "le status RPC ne confirme pas un worker survivant après l'arrêt individuel"
            )
        report["generation"] = asdict(generation)
        report["individual_worker_stop"] = {
            "stopped_worker": asdict(first),
            "stopped_worker_unit": asdict(first_unit_state),
            "stopped_worker_gone": first_gone,
            "stopped_worker_cgroup_processes": first_process_count,
            "surviving_worker": second_survival,
            "status_after_stop": status_after_individual_stop,
        }

        shutdown = runtime_probe._require_result(handle.call("shutdown"), "shutdown")
        if shutdown != {"accepted": True, "generation_id": generation.generation_id}:
            raise RuntimeError("réponse shutdown du daemon Supervisor inattendue")
        daemon_exit_state = runtime_probe._wait_unit_exited(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        runtime_probe._require_unit_exit_state(
            daemon_exit_state,
            scenario="arrêt normal du superviseur avec un worker survivant",
            expected_result="success",
            expected_exec_main_code=1,
            expected_exec_main_status=0,
        )
        daemon_stop = runtime_probe._run(
            [systemctl, "--user", "stop", handle.unit_name],
            timeout=20.0,
        )
        if daemon_stop.returncode != 0:
            raise RuntimeError(
                f"systemctl stop a échoué pour {handle.unit_name}: {daemon_stop.stderr.strip()}"
            )
        daemon_unit_state = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        second_unit_state = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=second.unit_name,
            expected_control_group=second.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        first_after_daemon = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=first.unit_name,
            expected_control_group=first.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        daemon_gone = runtime_probe._wait_process_exit(
            proc_root,
            generation.supervisor_pid,
            generation.supervisor_start_time_ticks,
            5.0,
        )
        second_gone = runtime_probe._wait_process_exit(
            proc_root,
            second.pid,
            second.start_time_ticks,
            5.0,
        )
        second_process_count = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, second.control_group)
        )
        if (
            daemon_gone is not True
            or second_gone is not True
            or daemon_unit_state.main_pid != 0
            or second_unit_state.main_pid != 0
            or second_process_count != 0
        ):
            raise RuntimeError(
                "l'arrêt du daemon n'a pas supprimé le worker survivant et vidé son cgroup"
            )

        for unit_name in (handle.unit_name, first.unit_name, second.unit_name):
            active_units.pop(unit_name, None)
        report["daemon_shutdown"] = {
            "daemon_exit": asdict(daemon_exit_state),
            "daemon_unit_after_stop": asdict(daemon_unit_state),
            "first_worker_unit_after_stop": asdict(first_after_daemon),
            "second_worker_unit_after_stop": asdict(second_unit_state),
            "daemon_gone": daemon_gone,
            "surviving_worker_gone": second_gone,
            "surviving_worker_cgroup_processes": second_process_count,
        }
        report["result"] = "success"
        exit_code = 0
    except Exception as error:
        report["result"] = "failure"
        report["reason"] = f"{type(error).__name__}: {error}"
    finally:
        cleanup_errors = cast(list[str], report["cleanup_errors"])
        for unit_name, control_group in reversed(list(active_units.items())):
            try:
                stopped = runtime_probe._run(
                    [systemctl, "--user", "stop", unit_name],
                    timeout=15.0,
                )
                if stopped.returncode != 0:
                    raise RuntimeError(stopped.stderr.strip() or "systemctl stop refusé")
                runtime_probe._wait_unit_terminated(
                    systemctl=systemctl,
                    unit_name=unit_name,
                    expected_control_group=control_group,
                    cgroup_root=cgroup_root,
                    timeout=20.0,
                )
                active_units.pop(unit_name, None)
            except Exception as error:
                cleanup_errors.append(f"{unit_name}: {type(error).__name__}: {error}")
        if exit_code == 0 and not active_units and not cleanup_errors:
            shutil.rmtree(temporary_root, ignore_errors=True)
        else:
            report["diagnostic_directory"] = str(temporary_root)

    print("SYSTEMD_SUPERVISOR_MULTI_WORKER_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
