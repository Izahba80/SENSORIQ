"""Runtime probe for multi-worker ownership through the real Supervisor daemon/RPC path.

The probe starts two workers concurrently through independent RPC clients in one generation,
stops a third worker through RPC, proves both concurrent workers remain alive, then verifies
daemon shutdown removes them.
It creates uniquely named temporary units and never changes system-wide settings.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from dataclasses import asdict
from pathlib import Path
from typing import cast

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.systemd_supervisor_launcher import SystemdSupervisorLauncher
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    require_worker_alive,
    spawn_workers_concurrently,
    stop_unit_and_wait,
    wait_unit_terminated,
)


def main() -> int:
    """Test concurrent RPC creation, individual isolation and daemon cleanup."""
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
    active_units_lock = threading.Lock()

    def register_active_unit(unit_name: str, control_group: str) -> None:
        with active_units_lock:
            active_units[unit_name] = control_group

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
        register_active_unit(first.unit_name, first.control_group)
        workdir = temporary_root / "multi-worker-work"
        concurrent_labels = (
            "runtime-probe-concurrent-client-a",
            "runtime-probe-concurrent-client-b",
        )
        concurrent_workers, concurrent_timings = spawn_workers_concurrently(
            generation.generation_id,
            supervisor_unit=handle.unit_name,
            labels=concurrent_labels,
            launcher=launcher,
            runtime_directory=runtime_directory,
            workdir=workdir,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            memory_max_bytes=memory_max_bytes,
            register_unit=register_active_unit,
        )
        workers = [first, *concurrent_workers]
        if (
            len({worker.worker_uuid for worker in workers}) != len(workers)
            or len({worker.pid for worker in workers}) != len(workers)
            or len({worker.unit_name for worker in workers}) != len(workers)
            or len({worker.control_group for worker in workers}) != len(workers)
        ):
            raise RuntimeError("les workers concurrents ne possèdent pas des identités distinctes")

        request_starts = [
            concurrent_timings[label]["request_started_at"]
            for label in concurrent_labels
        ]
        request_start_spread = max(request_starts) - min(request_starts)
        if request_start_spread > 2.0:
            raise RuntimeError(
                "les demandes RPC concurrentes n'ont pas démarré dans la même fenêtre"
            )
        request_origin = min(request_starts)
        concurrent_request_report = [
            {
                "label": label,
                "start_offset_s": round(
                    concurrent_timings[label]["request_started_at"] - request_origin,
                    4,
                ),
                "duration_s": round(
                    concurrent_timings[label]["response_received_at"]
                    - concurrent_timings[label]["request_started_at"],
                    4,
                ),
            }
            for label in concurrent_labels
        ]

        initial_status = runtime_probe._require_result(handle.call("status"), "status")
        if (
            initial_status.get("worker_count") != len(workers)
            or initial_status.get("alive_worker_count") != len(workers)
        ):
            raise RuntimeError(
                f"le daemon ne confirme pas les trois workers actifs: {initial_status}"
            )

        listed = runtime_probe._require_result(handle.call("list_workers"), "list_workers")
        listed_workers = listed.get("workers")
        if not isinstance(listed_workers, list) or len(listed_workers) != len(workers):
            raise RuntimeError("list_workers ne retourne pas exactement trois workers")
        listed_ids: set[str] = set()
        for item in listed_workers:
            if isinstance(item, dict):
                worker_uuid = item.get("worker_uuid")
                if isinstance(worker_uuid, str):
                    listed_ids.add(worker_uuid)
        if listed_ids != {worker.worker_uuid for worker in workers}:
            raise RuntimeError("list_workers ne retourne pas les trois identités attendues")
        report["concurrent_spawn"] = {
            "independent_clients": len(concurrent_labels),
            "requests_started_within_s": round(request_start_spread, 4),
            "requests": concurrent_request_report,
            "workers": [asdict(worker) for worker in concurrent_workers],
            "all_worker_identities_distinct": True,
            "initial_status": initial_status,
        }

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

        first_unit_state = wait_unit_terminated(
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
        # kill_worker already stopped this transient unit; do not stop it a second time.
        active_units.pop(first.unit_name, None)

        surviving_workers = [
            require_worker_alive(
                worker,
                systemctl=systemctl,
                proc_root=proc_root,
                cgroup_root=cgroup_root,
            )
            for worker in concurrent_workers
        ]
        status_after_individual_stop = runtime_probe._require_result(
            handle.call("status"),
            "status",
        )
        if (
            status_after_individual_stop.get("worker_count") != len(workers)
            or status_after_individual_stop.get("alive_worker_count") != len(concurrent_workers)
        ):
            raise RuntimeError(
                "le status RPC ne confirme pas deux workers survivants après l'arrêt individuel"
            )
        report["generation"] = asdict(generation)
        report["individual_worker_stop"] = {
            "stopped_worker": asdict(first),
            "stopped_worker_unit": asdict(first_unit_state),
            "stopped_worker_gone": first_gone,
            "stopped_worker_cgroup_processes": first_process_count,
            "surviving_workers": surviving_workers,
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
        stop_unit_and_wait(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            stop_timeout=20.0,
            wait_timeout=20.0,
        )
        daemon_unit_state = wait_unit_terminated(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        concurrent_worker_states: dict[str, runtime_probe.UnitState] = {}
        concurrent_worker_exit_checks: dict[str, bool] = {}
        concurrent_worker_cgroup_counts: dict[str, int | None] = {}
        for worker in concurrent_workers:
            worker_state = wait_unit_terminated(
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
            worker_process_count = runtime_probe._count_cgroup_processes(
                runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
            )
            concurrent_worker_states[worker.worker_uuid] = worker_state
            concurrent_worker_exit_checks[worker.worker_uuid] = worker_gone
            concurrent_worker_cgroup_counts[worker.worker_uuid] = worker_process_count
            if worker_gone is not True or worker_state.main_pid != 0 or worker_process_count != 0:
                raise RuntimeError(
                    f"l'arrêt du daemon n'a pas nettoyé le worker {worker.worker_uuid}"
                )

        first_after_daemon = wait_unit_terminated(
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
        concurrent_workers_gone = all(concurrent_worker_exit_checks.values())
        concurrent_workers_cgroups_empty = all(
            count == 0 for count in concurrent_worker_cgroup_counts.values()
        )
        concurrent_worker_units_inactive = all(
            state.main_pid == 0 for state in concurrent_worker_states.values()
        )
        if (
            daemon_gone is not True
            or not concurrent_workers_gone
            or not concurrent_workers_cgroups_empty
            or not concurrent_worker_units_inactive
            or daemon_unit_state.main_pid != 0
        ):
            raise RuntimeError(
                "l'arrêt du daemon n'a pas supprimé les workers concurrents et vidé leurs cgroups"
            )

        for unit_name in [
            handle.unit_name,
            first.unit_name,
            *(worker.unit_name for worker in concurrent_workers),
        ]:
            active_units.pop(unit_name, None)
        report["daemon_shutdown"] = {
            "daemon_exit": asdict(daemon_exit_state),
            "daemon_unit_after_stop": asdict(daemon_unit_state),
            "first_worker_unit_after_stop": asdict(first_after_daemon),
            "daemon_gone": daemon_gone,
            "concurrent_workers_after_stop": {
                worker_uuid: {
                    "unit": worker.unit_name,
                    "unit_state": asdict(concurrent_worker_states[worker_uuid]),
                    "worker_gone": concurrent_worker_exit_checks[worker_uuid],
                    "cgroup_processes": concurrent_worker_cgroup_counts[worker_uuid],
                }
                for worker in concurrent_workers
                for worker_uuid in (worker.worker_uuid,)
            },
            "all_concurrent_workers_gone": concurrent_workers_gone,
            "all_concurrent_worker_cgroups_empty": concurrent_workers_cgroups_empty,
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
                stop_unit_and_wait(
                    systemctl=systemctl,
                    unit_name=unit_name,
                    expected_control_group=control_group,
                    cgroup_root=cgroup_root,
                    stop_timeout=15.0,
                    wait_timeout=20.0,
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
