"""Runtime probe for external worker SIGKILL isolation under the real Supervisor daemon.

A real generation owns two systemd workers. One worker executes a detached process tree
and receives SIGKILL directly from the probe. The daemon and the second worker must remain
available; a replacement worker must start in a new cgroup before normal daemon shutdown.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import tempfile
import traceback
from dataclasses import asdict
from pathlib import Path
from typing import cast

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.systemd_supervisor_launcher import (
    SystemdSupervisorHandle,
    SystemdSupervisorLauncher,
)
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    require_worker_alive,
    spawn_worker,
    stop_unit_and_wait,
    unit_is_unloaded_and_cgroup_absent,
    wait_unit_terminated,
)
from benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe import (
    _process_parent_pid,
    _process_session_id,
    _wait_for_pid_file,
    validate_descendant_tree_identity,
)

from sensoriq.execution import store

LINUX_SIGKILL_STATUS = 9
WORKER_MEMORY_MAX_BYTES = 512 * 1024 * 1024


def validate_worker_sigkill_cleanup(
    *,
    worker_unit: runtime_probe.UnitState,
    worker_gone: bool,
    descendant_exit_results: list[dict[str, object]],
    worker_cgroup_processes: int | None,
) -> dict[str, bool]:
    """Require the SIGKILLed worker unit and all detached descendants to be gone."""
    runtime_probe._require_unit_exit_state(
        worker_unit,
        scenario="SIGKILL externe d'un worker appartenant au Supervisor réel",
        expected_result="signal",
        expected_exec_main_code=2,
        expected_exec_main_status=LINUX_SIGKILL_STATUS,
    )
    if worker_unit.main_pid != 0 or worker_unit.active_state not in {"inactive", "failed"}:
        raise RuntimeError("l'unité worker n'est pas terminée après SIGKILL")
    if worker_gone is not True:
        raise RuntimeError("le processus worker est encore présent après SIGKILL")
    if len(descendant_exit_results) != 4 or any(
        item.get("gone") is not True for item in descendant_exit_results
    ):
        raise RuntimeError("un ou plusieurs descendants détachés sont encore présents")
    if worker_cgroup_processes != 0:
        raise RuntimeError("le cgroup worker n'est pas vide après SIGKILL")
    return {
        "worker_gone": True,
        "all_detached_descendants_gone": True,
        "worker_cgroup_empty": True,
    }


def _reset_failed_unit(
    *,
    systemctl: str,
    unit_name: str,
    control_group: str,
    cgroup_root: Path,
) -> str:
    """Reset a failed transient unit only after its cgroup is proven empty."""
    shown = runtime_probe._run(
        [
            systemctl,
            "--user",
            "show",
            unit_name,
            "--no-pager",
            "--property=LoadState",
            "--property=ActiveState",
        ],
        timeout=8.0,
    )
    if shown.returncode != 0:
        if unit_is_unloaded_and_cgroup_absent(
            systemctl=systemctl,
            unit_name=unit_name,
            control_group=control_group,
            cgroup_root=cgroup_root,
        ):
            return "already_unloaded"
        raise RuntimeError(f"systemctl show a échoué pour {unit_name}: {shown.stderr.strip()}")

    properties = runtime_probe._parse_unit_properties(
        shown.stdout,
        required={"LoadState", "ActiveState"},
    )
    load_state = properties.get("LoadState")
    active_state = properties.get("ActiveState")
    if load_state == "not-found":
        if unit_is_unloaded_and_cgroup_absent(
            systemctl=systemctl,
            unit_name=unit_name,
            control_group=control_group,
            cgroup_root=cgroup_root,
        ):
            return "already_unloaded"
        raise RuntimeError(f"unité {unit_name} déchargée mais cgroup encore présent")
    if active_state == "inactive":
        count = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, control_group)
        )
        if count not in {0, None}:
            raise RuntimeError(f"cgroup non vide après arrêt de {unit_name}: {count}")
        return "not_required_inactive"
    if active_state != "failed":
        raise RuntimeError(f"état inattendu avant reset-failed pour {unit_name}: {active_state!r}")

    reset = runtime_probe._run(
        [systemctl, "--user", "reset-failed", unit_name],
        timeout=8.0,
    )
    if reset.returncode != 0:
        raise RuntimeError(
            f"systemctl reset-failed a échoué pour {unit_name}: {reset.stderr.strip()}"
        )
    count = runtime_probe._count_cgroup_processes(
        runtime_probe._cgroup_directory(cgroup_root, control_group)
    )
    if count not in {0, None}:
        raise RuntimeError(f"cgroup non vide après reset-failed pour {unit_name}: {count}")
    return "reset"


def _require_status(
    handle: SystemdSupervisorHandle,
    *,
    worker_count: int,
    alive_worker_count: int,
) -> dict[str, object]:
    """Require exact worker inventory counts from the real daemon RPC endpoint."""
    response = runtime_probe._require_result(handle.call("status"), "status")
    if (
        response.get("generation_id") != handle.generation_id
        or response.get("worker_count") != worker_count
        or response.get("alive_worker_count") != alive_worker_count
        or response.get("monitor_failed") is not False
        or response.get("shutdown_requested") is not False
    ):
        raise RuntimeError(f"status RPC inattendu: {response!r}")
    return response


def _capture_detached_tree(
    *,
    worker_pid: int,
    worker_start_time_ticks: int,
    worker_cgroup: str,
    workdir: Path,
    proc_root: Path,
) -> tuple[list[dict[str, object]], dict[int, int], str]:
    """Capture two detached branches and two leaves owned by one worker cgroup."""
    pid_file = workdir / "detached-tree-pids.json"
    pid_record = _wait_for_pid_file(pid_file, timeout=20.0)
    if pid_record.get("worker") != worker_pid:
        raise RuntimeError("le PID publié par la tâche diffère du MainPID systemd")
    branches = pid_record.get("branches")
    if not isinstance(branches, list):
        raise RuntimeError("la tâche n'a pas publié la liste des branches")
    branch_pids = [pid for pid in branches if type(pid) is int and pid > 1]
    if len(branch_pids) != 2 or len(set(branch_pids)) != 2:
        raise RuntimeError("la tâche n'a pas publié deux PID de branches distincts")
    if runtime_probe._process_start_time(proc_root, worker_pid) != worker_start_time_ticks:
        raise RuntimeError("le worker a disparu avant la capture de ses descendants")

    worker_session_id = _process_session_id(proc_root, worker_pid)
    descendants: list[dict[str, object]] = []
    start_times: dict[int, int] = {}
    for index, branch_pid in enumerate(branch_pids):
        branch_record = _wait_for_pid_file(
            workdir / f"detached-branch-{index}.json",
            timeout=20.0,
        )
        leaf_record = _wait_for_pid_file(
            workdir / f"detached-leaf-{index}.json",
            timeout=20.0,
        )
        if branch_record.get("pid") != branch_pid or branch_record.get("ppid") != worker_pid:
            raise RuntimeError("la branche n'est pas un enfant direct du worker")
        leaf_pid = branch_record.get("leaf_pid")
        if type(leaf_pid) is not int or leaf_pid <= 1:
            raise RuntimeError("PID feuille invalide")
        if leaf_record.get("pid") != leaf_pid or leaf_record.get("ppid") != branch_pid:
            raise RuntimeError("la feuille n'est pas un enfant direct de sa branche")

        for role, pid, expected_parent in (
            ("branch", branch_pid, worker_pid),
            ("leaf", leaf_pid, branch_pid),
        ):
            start_time = runtime_probe._process_start_time(proc_root, pid)
            if start_time is None:
                raise RuntimeError(f"le descendant PID {pid} a disparu avant SIGKILL")
            if _process_parent_pid(proc_root, pid) != expected_parent:
                raise RuntimeError(f"relation parent/enfant inattendue pour le PID {pid}")
            control_group = runtime_probe._process_cgroup(proc_root, pid)
            if control_group != worker_cgroup:
                raise RuntimeError(f"le descendant PID {pid} ne partage pas le cgroup worker")
            start_times[pid] = start_time
            descendants.append(
                {
                    "role": role,
                    "pid": pid,
                    "parent_pid": expected_parent,
                    "session_id": _process_session_id(proc_root, pid),
                    "control_group": control_group,
                }
            )

    tree_identity = validate_descendant_tree_identity(
        worker_pid=worker_pid,
        worker_session_id=worker_session_id,
        worker_cgroup=worker_cgroup,
        descendants=descendants,
    )
    return tree_identity, start_times, str(pid_record.get("execution_id", ""))


def main() -> int:
    """SIGKILL one real worker while proving daemon and peer-worker availability."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generation": {},
        "victim_sigkill": {},
        "survivor_after_sigkill": {},
        "replacement_worker": {},
        "daemon_shutdown": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_WORKER_SIGKILL_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None:
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_WORKER_SIGKILL_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-worker-sigkill-"))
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
    stage = "start_generation"

    try:
        label = "worker-sigkill-real-supervisor"
        handle, generation = runtime_probe._start_generation(
            label=label,
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=WORKER_MEMORY_MAX_BYTES,
        )
        report["generation"] = asdict(generation)
        victim = generation.worker
        workdir = temporary_root / f"{label}-work"
        database = temporary_root / f"{label}.sqlite"
        pid_file = workdir / "detached-tree-pids.json"

        stage = "enqueue_task"
        connection = store.connect(database, synchronous="NORMAL")
        try:
            execution_id = store.enqueue(
                connection,
                "ignore_cancel",
                {
                    "spawn_child": True,
                    "detach_child": True,
                    "spawn_descendant_tree": True,
                    "pid_file": str(pid_file),
                    "seconds": 600,
                },
            )
        finally:
            connection.close()

        stage = "capture_detached_descendant_tree"
        tree_identity, descendant_start_times, published_execution_id = _capture_detached_tree(
            worker_pid=victim.pid,
            worker_start_time_ticks=victim.start_time_ticks,
            worker_cgroup=victim.control_group,
            workdir=workdir,
            proc_root=proc_root,
        )
        if published_execution_id and published_execution_id != execution_id:
            raise RuntimeError("identifiant d'exécution publié inattendu")
        with store.connect(database, synchronous="NORMAL") as connection:
            row = connection.execute(
                "SELECT state, worker_id FROM execution WHERE id = ?",
                (execution_id,),
            ).fetchone()
        if row is None or row["state"] != "running" or row["worker_id"] != victim.worker_uuid:
            raise RuntimeError("la tâche de preuve n'est pas exécutée par le worker ciblé")

        stage = "verify_victim_task_and_cgroup"
        victim_processes_before = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, victim.control_group)
        )
        if victim_processes_before != 5:
            raise RuntimeError(
                "le cgroup worker ne contient pas exactement le worker et ses quatre descendants"
            )

        def register_unit(unit_name: str, control_group: str) -> None:
            active_units[unit_name] = control_group

        stage = "spawn_survivor_worker"
        survivor = spawn_worker(
            handle,
            label="runtime-probe-worker-sigkill-survivor",
            launcher=launcher,
            workdir=workdir,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            memory_max_bytes=WORKER_MEMORY_MAX_BYTES,
            register_unit=register_unit,
        )
        if (
            survivor.worker_uuid == victim.worker_uuid
            or survivor.pid == victim.pid
            or survivor.unit_name == victim.unit_name
            or survivor.control_group == victim.control_group
        ):
            raise RuntimeError("le worker survivant partage une identité avec le worker ciblé")
        stage = "verify_survivor_and_initial_status"
        survivor_live_before = require_worker_alive(
            survivor,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        initial_status = _require_status(
            handle,
            worker_count=2,
            alive_worker_count=2,
        )
        ping_before = runtime_probe._require_result(handle.call("ping"), "ping")
        if ping_before != {"ok": True, "generation_id": generation.generation_id}:
            raise RuntimeError("le ping RPC initial ne confirme pas la génération attendue")

        if runtime_probe._process_start_time(proc_root, victim.pid) != victim.start_time_ticks:
            raise RuntimeError("MainPID worker modifié avant SIGKILL")
        stage = "send_external_sigkill"
        os.kill(victim.pid, signal.SIGKILL)

        stage = "observe_victim_sigkill_exit_status"
        victim_unit_after_sigkill = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=victim.unit_name,
            expected_control_group=victim.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        victim_gone = runtime_probe._wait_process_exit(
            proc_root,
            victim.pid,
            victim.start_time_ticks,
            5.0,
        )
        descendant_exit_results: list[dict[str, object]] = []
        for descendant in tree_identity:
            pid = cast(int, descendant["pid"])
            gone = runtime_probe._wait_process_exit(
                proc_root,
                pid,
                descendant_start_times[pid],
                10.0,
            )
            descendant_exit_results.append({"role": descendant["role"], "pid": pid, "gone": gone})
        victim_processes_after = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, victim.control_group)
        )
        cleanup_validation = validate_worker_sigkill_cleanup(
            worker_unit=victim_unit_after_sigkill,
            worker_gone=victim_gone,
            descendant_exit_results=descendant_exit_results,
            worker_cgroup_processes=victim_processes_after,
        )

        stage = "verify_daemon_and_survivor_after_sigkill"
        daemon_ping_after = runtime_probe._require_result(handle.call("ping"), "ping")
        if daemon_ping_after != {"ok": True, "generation_id": generation.generation_id}:
            raise RuntimeError("le Supervisor réel ne répond plus après SIGKILL du worker")
        survivor_live_after = require_worker_alive(
            survivor,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        status_after_sigkill = _require_status(
            handle,
            worker_count=2,
            alive_worker_count=1,
        )
        listed = runtime_probe._require_result(handle.call("list_workers"), "list_workers")
        listed_workers = listed.get("workers")
        if not isinstance(listed_workers, list):
            raise RuntimeError("list_workers n'a pas retourné une liste")
        snapshots = {
            item.get("worker_uuid"): item
            for item in listed_workers
            if isinstance(item, dict) and isinstance(item.get("worker_uuid"), str)
        }
        victim_snapshot = snapshots.get(victim.worker_uuid)
        survivor_snapshot = snapshots.get(survivor.worker_uuid)
        if (
            victim_snapshot is None
            or victim_snapshot.get("alive") is not False
            or survivor_snapshot is None
            or survivor_snapshot.get("alive") is not True
        ):
            raise RuntimeError("list_workers ne reflète pas la mort isolée du worker ciblé")

        report["survivor_after_sigkill"] = {
            "worker": asdict(survivor),
            "live_state_before_sigkill": survivor_live_before,
            "live_state_after_sigkill": survivor_live_after,
            "daemon_ping_after_sigkill": daemon_ping_after,
            "status_after_sigkill": status_after_sigkill,
        }

        stage = "reconcile_sigkilled_worker"
        reconciled = runtime_probe._require_result(
            handle.call(
                "kill_worker",
                {
                    "worker_uuid": victim.worker_uuid,
                    "reason": "runtime_probe_external_sigkill_reconciliation",
                },
            ),
            "kill_worker",
        )
        if reconciled.get("alive") is not False or reconciled.get("killed") is not True:
            raise RuntimeError("le Supervisor n'a pas réconcilié le worker déjà tué par SIGKILL")
        report["victim_sigkill"] = {
            "initial_status": initial_status,
            "signal": "SIGKILL",
            "execution_id": execution_id,
            "worker": asdict(victim),
            "detached_descendant_tree": tree_identity,
            "worker_cgroup_processes_before_sigkill": victim_processes_before,
            "worker_unit_after_sigkill": asdict(victim_unit_after_sigkill),
            "worker_gone": victim_gone,
            "detached_descendant_exit_results": descendant_exit_results,
            "worker_cgroup_processes_after_sigkill": victim_processes_after,
            "cleanup_validation": cleanup_validation,
            "rpc_snapshot_before_reconciliation": victim_snapshot,
            "rpc_reconciliation": reconciled,
            "systemd_failed_state_cleanup": None,
        }
        victim_reset = _reset_failed_unit(
            systemctl=systemctl,
            unit_name=victim.unit_name,
            control_group=victim.control_group,
            cgroup_root=cgroup_root,
        )
        victim_details = cast(dict[str, object], report["victim_sigkill"])
        victim_details["systemd_failed_state_cleanup"] = victim_reset
        active_units.pop(victim.unit_name, None)

        stage = "spawn_replacement_worker"
        replacement = spawn_worker(
            handle,
            label="runtime-probe-worker-sigkill-replacement",
            launcher=launcher,
            workdir=workdir,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            memory_max_bytes=WORKER_MEMORY_MAX_BYTES,
            register_unit=register_unit,
        )
        if (
            replacement.worker_uuid in {victim.worker_uuid, survivor.worker_uuid}
            or replacement.pid in {victim.pid, survivor.pid}
            or replacement.unit_name in {victim.unit_name, survivor.unit_name}
            or replacement.control_group in {victim.control_group, survivor.control_group}
        ):
            raise RuntimeError("le worker de remplacement réutilise une identité existante")
        replacement_live = require_worker_alive(
            replacement,
            systemctl=systemctl,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
        )
        final_running_status = _require_status(
            handle,
            worker_count=3,
            alive_worker_count=2,
        )
        report["replacement_worker"] = {
            "worker": asdict(replacement),
            "live_state": replacement_live,
            "status_after_replacement": final_running_status,
            "identity_distinct_from_victim_and_survivor": True,
        }

        stage = "shutdown_supervisor_normally"
        shutdown = runtime_probe._require_result(handle.call("shutdown"), "shutdown")
        if shutdown != {"accepted": True, "generation_id": generation.generation_id}:
            raise RuntimeError("réponse shutdown du daemon Supervisor inattendue")
        stage = "verify_daemon_and_worker_shutdown"
        daemon_exit = runtime_probe._wait_unit_exited(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        runtime_probe._require_unit_exit_state(
            daemon_exit,
            scenario="arrêt normal après SIGKILL isolé et remplacement worker",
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
        daemon_gone = runtime_probe._wait_process_exit(
            proc_root,
            generation.supervisor_pid,
            generation.supervisor_start_time_ticks,
            5.0,
        )
        daemon_processes_after = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, generation.control_group)
        )
        worker_shutdown: dict[str, dict[str, object]] = {}
        for worker in (survivor, replacement):
            unit_state = wait_unit_terminated(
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
            process_count = runtime_probe._count_cgroup_processes(
                runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
            )
            if worker_gone is not True or unit_state.main_pid != 0 or process_count != 0:
                raise RuntimeError(
                    f"l'arrêt du daemon n'a pas nettoyé le worker {worker.worker_uuid}"
                )
            worker_shutdown[worker.worker_uuid] = {
                "unit_state": asdict(unit_state),
                "worker_gone": worker_gone,
                "cgroup_processes": process_count,
            }
            active_units.pop(worker.unit_name, None)

        if (
            daemon_gone is not True
            or daemon_after_stop.main_pid != 0
            or daemon_processes_after != 0
        ):
            raise RuntimeError("le daemon Supervisor ou son cgroup n'a pas été nettoyé")
        active_units.pop(handle.unit_name, None)
        report["daemon_shutdown"] = {
            "shutdown_response": shutdown,
            "daemon_exit": asdict(daemon_exit),
            "daemon_unit_after_stop": asdict(daemon_after_stop),
            "daemon_gone": daemon_gone,
            "daemon_cgroup_processes": daemon_processes_after,
            "workers_after_stop": worker_shutdown,
            "all_surviving_workers_gone": all(
                item["worker_gone"] is True for item in worker_shutdown.values()
            ),
            "all_surviving_worker_cgroups_empty": all(
                item["cgroup_processes"] == 0 for item in worker_shutdown.values()
            ),
        }
        report["result"] = "success"
        exit_code = 0

    except Exception as error:
        report["result"] = "failure"
        report["failure_stage"] = stage
        report["reason"] = f"{type(error).__name__}: {error}"
        report["traceback"] = traceback.format_exc().strip()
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
                _reset_failed_unit(
                    systemctl=systemctl,
                    unit_name=unit_name,
                    control_group=control_group,
                    cgroup_root=cgroup_root,
                )
                active_units.pop(unit_name, None)
            except Exception as error:
                cleanup_errors.append(f"{unit_name}: {type(error).__name__}: {error}")
        if exit_code == 0 and not active_units and not cleanup_errors:
            shutil.rmtree(temporary_root, ignore_errors=True)
        else:
            report["diagnostic_directory"] = str(temporary_root)

    print("SYSTEMD_SUPERVISOR_WORKER_SIGKILL_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
