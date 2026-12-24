"""Runtime probe for isolation between two simultaneously active Supervisor generations.

Two real systemd daemon generations each own one worker. The probe stops the first
generation while proving that the second daemon and worker remain live, then stops
the second generation and verifies both cgroups are empty.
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
from benchmarks.s2_executions.supervisor_identity import (
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_supervisor_launcher import (
    SystemdSupervisorHandle,
    SystemdSupervisorLauncher,
)
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    require_worker_alive,
    stop_unit_and_wait,
    wait_unit_terminated,
)
from benchmarks.s2_executions.systemd_supervisor_runtime_probe import GenerationProbe


def validate_generation_isolation(
    generations: list[GenerationProbe],
) -> dict[str, object]:
    """Require two generations to have disjoint kernel and systemd identities."""
    if len(generations) != 2:
        raise RuntimeError("exactement deux générations sont requises")

    generation_ids = [item.generation_id for item in generations]
    supervisor_units = [item.unit_name for item in generations]
    supervisor_pids = [item.supervisor_pid for item in generations]
    supervisor_cgroups = [item.control_group for item in generations]
    worker_uuids = [item.worker.worker_uuid for item in generations]
    worker_pids = [item.worker.pid for item in generations]
    worker_units = [item.worker.unit_name for item in generations]
    worker_cgroups = [item.worker.control_group for item in generations]

    if len(set(generation_ids)) != 2:
        raise RuntimeError("collision d'identifiant entre générations")
    if any(item.unit_name != supervisor_unit_name(item.generation_id) for item in generations):
        raise RuntimeError("une unité Supervisor ne correspond pas à sa génération")
    if len(set(supervisor_units)) != 2:
        raise RuntimeError("collision d'unité Supervisor entre générations")
    if len(set(supervisor_pids)) != 2 or any(pid <= 1 for pid in supervisor_pids):
        raise RuntimeError("collision ou PID Supervisor invalide entre générations")
    if len(set(supervisor_cgroups)) != 2:
        raise RuntimeError("collision de cgroup Supervisor entre générations")

    for item in generations:
        if item.worker.unit_name != worker_unit_name(
            item.generation_id,
            item.worker.worker_uuid,
        ):
            raise RuntimeError("une unité worker ne correspond pas à sa génération")
    if len(set(worker_uuids)) != 2:
        raise RuntimeError("collision d'UUID worker entre générations")
    if len(set(worker_pids)) != 2 or any(pid <= 1 for pid in worker_pids):
        raise RuntimeError("collision ou PID worker invalide entre générations")
    if len(set(worker_units)) != 2:
        raise RuntimeError("collision d'unité worker entre générations")
    if len(set(worker_cgroups)) != 2:
        raise RuntimeError("collision de cgroup worker entre générations")

    all_units = supervisor_units + worker_units
    all_pids = supervisor_pids + worker_pids
    all_cgroups = supervisor_cgroups + worker_cgroups
    if len(set(all_units)) != 4:
        raise RuntimeError("collision d'unité systemd entre daemon et workers")
    if len(set(all_pids)) != 4:
        raise RuntimeError("collision de PID entre daemon et workers")
    if len(set(all_cgroups)) != 4:
        raise RuntimeError("collision de cgroup entre daemon et workers")

    return {
        "generation_ids_distinct": True,
        "supervisor_units_distinct": True,
        "supervisor_pids_distinct": True,
        "supervisor_cgroups_distinct": True,
        "worker_uuids_distinct": True,
        "worker_pids_distinct": True,
        "worker_units_distinct": True,
        "worker_cgroups_distinct": True,
        "all_daemon_worker_units_distinct": True,
        "all_daemon_worker_pids_distinct": True,
        "all_daemon_worker_cgroups_distinct": True,
    }


def _require_generation_alive(
    handle: SystemdSupervisorHandle,
    generation: GenerationProbe,
    *,
    systemctl: str,
    proc_root: Path,
    cgroup_root: Path,
) -> dict[str, object]:
    """Prove that the daemon, RPC endpoint and owned worker are all still live."""
    daemon_state = runtime_probe._unit_state(systemctl, handle.unit_name)
    if (
        daemon_state.active_state != "active"
        or daemon_state.sub_state != "running"
        or daemon_state.main_pid != generation.supervisor_pid
        or daemon_state.control_group != generation.control_group
    ):
        raise RuntimeError(
            f"la génération {generation.generation_id} n'est plus active: {daemon_state!r}"
        )

    ping = runtime_probe._require_result(handle.call("ping"), "ping")
    if ping != {"ok": True, "generation_id": generation.generation_id}:
        raise RuntimeError("le ping RPC ne confirme pas la génération attendue")

    status = runtime_probe._require_result(handle.call("status"), "status")
    if (
        status.get("generation_id") != generation.generation_id
        or status.get("worker_count") != 1
        or status.get("alive_worker_count") != 1
        or status.get("monitor_failed") is not False
        or status.get("shutdown_requested") is not False
    ):
        raise RuntimeError(
            f"le status RPC de la génération {generation.generation_id} est inattendu: "
            f"{status!r}"
        )

    worker_state = require_worker_alive(
        generation.worker,
        systemctl=systemctl,
        proc_root=proc_root,
        cgroup_root=cgroup_root,
    )
    return {
        "daemon_unit": asdict(daemon_state),
        "daemon_pid": generation.supervisor_pid,
        "worker": worker_state,
        "status": status,
    }


def _stop_generation(
    handle: SystemdSupervisorHandle,
    generation: GenerationProbe,
    *,
    systemctl: str,
    proc_root: Path,
    cgroup_root: Path,
    active_units: dict[str, str],
) -> dict[str, object]:
    """Stop one generation and prove its daemon and worker cgroups are empty."""
    shutdown = runtime_probe._require_result(handle.call("shutdown"), "shutdown")
    if shutdown != {"accepted": True, "generation_id": generation.generation_id}:
        raise RuntimeError(
            f"réponse shutdown inattendue pour la génération {generation.generation_id}"
        )

    daemon_exit = runtime_probe._wait_unit_exited(
        systemctl=systemctl,
        unit_name=handle.unit_name,
        expected_control_group=generation.control_group,
        cgroup_root=cgroup_root,
        timeout=20.0,
    )
    runtime_probe._require_unit_exit_state(
        daemon_exit,
        scenario=f"arrêt normal de la génération {generation.generation_id}",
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
    daemon_after_stop = wait_unit_terminated(
        systemctl=systemctl,
        unit_name=handle.unit_name,
        expected_control_group=generation.control_group,
        cgroup_root=cgroup_root,
        timeout=20.0,
    )

    worker_after_stop = wait_unit_terminated(
        systemctl=systemctl,
        unit_name=generation.worker.unit_name,
        expected_control_group=generation.worker.control_group,
        cgroup_root=cgroup_root,
        timeout=20.0,
    )
    worker_gone = runtime_probe._wait_process_exit(
        proc_root,
        generation.worker.pid,
        generation.worker.start_time_ticks,
        5.0,
    )
    worker_cgroup_processes = runtime_probe._count_cgroup_processes(
        runtime_probe._cgroup_directory(cgroup_root, generation.worker.control_group)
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

    if (
        daemon_after_stop.main_pid != 0
        or worker_after_stop.main_pid != 0
        or daemon_gone is not True
        or worker_gone is not True
        or daemon_cgroup_processes != 0
        or worker_cgroup_processes != 0
    ):
        raise RuntimeError(
            f"la génération {generation.generation_id} n'a pas été nettoyée intégralement"
        )

    active_units.pop(generation.worker.unit_name, None)
    active_units.pop(handle.unit_name, None)
    return {
        "shutdown_response": shutdown,
        "daemon_exit": asdict(daemon_exit),
        "daemon_unit_after_stop": asdict(daemon_after_stop),
        "worker_unit_after_stop": asdict(worker_after_stop),
        "daemon_gone": daemon_gone,
        "worker_gone": worker_gone,
        "daemon_cgroup_processes": daemon_cgroup_processes,
        "worker_cgroup_processes": worker_cgroup_processes,
    }


def main() -> int:
    """Test isolation while two independent systemd generations overlap in time."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generations": {},
        "identity_isolation": {},
        "stop_first_generation": {},
        "second_generation_after_first_stop": {},
        "stop_second_generation": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_MULTI_GENERATION_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None:
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_MULTI_GENERATION_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-multi-generation-"))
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
        handle_a, generation_a = runtime_probe._start_generation(
            label="generation-a",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=memory_max_bytes,
        )
        active_units[generation_a.worker.unit_name] = generation_a.worker.control_group

        handle_b, generation_b = runtime_probe._start_generation(
            label="generation-b",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=memory_max_bytes,
        )
        active_units[generation_b.worker.unit_name] = generation_b.worker.control_group

        identity_report = validate_generation_isolation([generation_a, generation_b])
        live_a = _require_generation_alive(
            handle_a,
            generation_a,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        live_b = _require_generation_alive(
            handle_b,
            generation_b,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        report["generations"] = {
            generation_a.generation_id: {
                "identity": asdict(generation_a),
                "live_state": live_a,
            },
            generation_b.generation_id: {
                "identity": asdict(generation_b),
                "live_state": live_b,
            },
        }
        report["identity_isolation"] = identity_report

        stopped_a = _stop_generation(
            handle_a,
            generation_a,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
        )
        report["stop_first_generation"] = stopped_a

        surviving_b = _require_generation_alive(
            handle_b,
            generation_b,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        report["second_generation_after_first_stop"] = surviving_b

        stopped_b = _stop_generation(
            handle_b,
            generation_b,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
        )
        report["stop_second_generation"] = stopped_b
        report["result"] = "success"
        exit_code = 0
    except Exception as error:
        report["result"] = "failure"
        report["reason"] = f"{type(error).__name__}: {error}"
    finally:
        cleanup_errors = cast(list[str], report["cleanup_errors"])
        # Stop daemon units first: BindsTo must tear down their worker units.
        remaining_units = sorted(
            active_units.items(),
            key=lambda item: (not item[0].startswith("sensoriq-supervisor-"), item[0]),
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

    print("SYSTEMD_SUPERVISOR_MULTI_GENERATION_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
