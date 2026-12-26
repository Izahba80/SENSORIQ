"""Prove systemd removes a detached worker process tree after daemon SIGKILL.

The worker unit is bound to the generation-owned Supervisor unit. Killing only the
Supervisor MainPID must deactivate the owner unit, stop the worker unit and remove
all detached descendants from the worker cgroup.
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
from benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe import (
    _process_parent_pid,
    _process_session_id,
    _wait_for_pid_file,
    validate_descendant_tree_identity,
)

from sensoriq.execution import store

LINUX_SIGKILL_STATUS = 9


def _read_worker_dependency_properties(*, systemctl: str, unit_name: str) -> dict[str, str]:
    """Read dependency fields and every field required by the unit parser."""
    result = runtime_probe._run(
        [
            systemctl,
            "--user",
            "show",
            unit_name,
            "--no-pager",
            "--property=ActiveState",
            "--property=SubState",
            "--property=MainPID",
            "--property=ControlGroup",
            "--property=KillMode",
            "--property=BindsTo",
            "--property=After",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"systemctl show a échoué pour {unit_name}: {result.stderr.strip()}")
    return runtime_probe._parse_unit_properties(result.stdout)


def _reset_failed_units(
    *,
    systemctl: str,
    unit_states: dict[str, runtime_probe.UnitState],
) -> dict[str, str]:
    """Reset only units still marked failed; inactive transient units need no reset."""
    cleanup: dict[str, str] = {}
    for unit_name, unit_state in unit_states.items():
        if unit_state.active_state == "inactive":
            cleanup[unit_name] = "not_required_inactive"
            continue
        if unit_state.active_state != "failed":
            raise RuntimeError(
                f"état systemd inattendu pour {unit_name}: {unit_state.active_state}"
            )
        result = runtime_probe._run(
            [systemctl, "--user", "reset-failed", unit_name],
            timeout=8.0,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"systemctl reset-failed a échoué pour {unit_name}: {result.stderr.strip()}"
            )
        cleanup[unit_name] = "reset"
    return cleanup


def validate_supervisor_sigkill_cleanup(
    *,
    supervisor_exit: runtime_probe.UnitState,
    worker_unit: runtime_probe.UnitState,
    worker_gone: bool,
    descendant_exit_results: list[dict[str, object]],
    worker_cgroup_processes: int | None,
    supervisor_cgroup_processes: int | None,
) -> dict[str, bool]:
    """Require SIGKILL of the daemon to stop its bound worker and all descendants."""
    runtime_probe._require_unit_exit_state(
        supervisor_exit,
        scenario="SIGKILL du superviseur propriétaire",
        expected_result="signal",
        expected_exec_main_code=2,
        expected_exec_main_status=LINUX_SIGKILL_STATUS,
    )
    if supervisor_exit.main_pid != 0 or supervisor_exit.active_state not in {"inactive", "failed"}:
        raise RuntimeError("l'unité superviseur n'est pas terminée après SIGKILL")
    if worker_unit.main_pid != 0 or worker_unit.active_state not in {"inactive", "failed"}:
        raise RuntimeError("l'unité worker liée au superviseur n'est pas terminée")
    if worker_gone is not True:
        raise RuntimeError("le processus worker est encore présent après le crash du superviseur")
    if len(descendant_exit_results) != 4 or any(
        result.get("gone") is not True for result in descendant_exit_results
    ):
        raise RuntimeError("un ou plusieurs descendants détachés sont encore présents")
    if worker_cgroup_processes != 0:
        raise RuntimeError("le cgroup worker n'est pas vide après le crash du superviseur")
    if supervisor_cgroup_processes != 0:
        raise RuntimeError("le cgroup superviseur n'est pas vide après SIGKILL")
    return {
        "supervisor_gone": True,
        "worker_gone": True,
        "all_detached_descendants_gone": True,
        "worker_cgroup_empty": True,
        "supervisor_cgroup_empty": True,
    }


def main() -> int:
    """Kill the real daemon MainPID and verify systemd dependency cleanup."""
    available, reason, runtime_directory = runtime_probe._preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "generation": {},
        "dependency": {},
        "detached_descendant_tree": {},
        "supervisor_sigkill": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_SIGKILL_DESCENDANT_TREE_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None or os.name != "posix":
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_SIGKILL_DESCENDANT_TREE_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-sigkill-tree-"))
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
        label = "supervisor-sigkill-descendant-tree"
        handle, generation = runtime_probe._start_generation(
            label=label,
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=512 * 1024 * 1024,
        )
        worker = generation.worker
        active_units[worker.unit_name] = worker.control_group

        worker_properties = _read_worker_dependency_properties(
            systemctl=systemctl,
            unit_name=worker.unit_name,
        )
        if (
            worker_properties.get("KillMode") != "control-group"
            or handle.unit_name not in worker_properties.get("BindsTo", "").split()
            or handle.unit_name not in worker_properties.get("After", "").split()
        ):
            raise RuntimeError("les propriétés BindsTo/After/KillMode du worker sont inattendues")
        report["dependency"] = {
            "worker_kill_mode": worker_properties["KillMode"],
            "worker_binds_to_supervisor": handle.unit_name in worker_properties["BindsTo"].split(),
            "worker_after_supervisor": handle.unit_name in worker_properties["After"].split(),
        }

        database = temporary_root / f"{label}.sqlite"
        workdir = temporary_root / f"{label}-work"
        pid_file = workdir / "detached-tree-pids.json"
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

        pid_record = _wait_for_pid_file(pid_file, timeout=20.0)
        worker_pid = pid_record.get("worker")
        branch_pids = pid_record.get("branches")
        if type(worker_pid) is not int or worker_pid != worker.pid:
            raise RuntimeError("le PID worker publié par la tâche diffère du MainPID systemd")
        if not isinstance(branch_pids, list):
            raise RuntimeError("la tâche n'a pas publié la liste des branches")
        branch_ids = [pid for pid in branch_pids if type(pid) is int and pid > 1]
        if len(branch_ids) != 2 or len(set(branch_ids)) != 2:
            raise RuntimeError("la tâche n'a pas publié deux PID de branches distincts")

        worker_session_id = _process_session_id(proc_root, worker.pid)
        worker_cgroup = runtime_probe._process_cgroup(proc_root, worker.pid)
        if worker_cgroup != worker.control_group:
            raise RuntimeError("le worker n'appartient pas au cgroup systemd annoncé")

        descendants: list[dict[str, object]] = []
        descendant_start_times: dict[int, int] = {}
        for index, branch_pid in enumerate(branch_ids):
            branch_record = _wait_for_pid_file(
                workdir / f"detached-branch-{index}.json",
                timeout=20.0,
            )
            leaf_record = _wait_for_pid_file(
                workdir / f"detached-leaf-{index}.json",
                timeout=20.0,
            )
            if branch_record.get("pid") != branch_pid or branch_record.get("ppid") != worker.pid:
                raise RuntimeError("la branche n'est pas un enfant direct du worker")
            leaf_pid = branch_record.get("leaf_pid")
            if type(leaf_pid) is not int or leaf_pid <= 1:
                raise RuntimeError("PID feuille invalide")
            if leaf_record.get("pid") != leaf_pid or leaf_record.get("ppid") != branch_pid:
                raise RuntimeError("la feuille n'est pas un enfant direct de sa branche")

            for role, pid, expected_parent in (
                ("branch", branch_pid, worker.pid),
                ("leaf", leaf_pid, branch_pid),
            ):
                start_time = runtime_probe._process_start_time(proc_root, pid)
                if start_time is None:
                    raise RuntimeError(f"le descendant PID {pid} a disparu avant SIGKILL")
                parent_pid = _process_parent_pid(proc_root, pid)
                if parent_pid != expected_parent:
                    raise RuntimeError(f"relation parent/enfant inattendue pour le PID {pid}")
                cgroup = runtime_probe._process_cgroup(proc_root, pid)
                if cgroup != worker_cgroup:
                    raise RuntimeError(f"le descendant PID {pid} ne partage pas le cgroup worker")
                descendant_start_times[pid] = start_time
                descendants.append(
                    {
                        "role": role,
                        "pid": pid,
                        "parent_pid": parent_pid,
                        "session_id": _process_session_id(proc_root, pid),
                        "control_group": cgroup,
                    }
                )

        tree_identity = validate_descendant_tree_identity(
            worker_pid=worker.pid,
            worker_session_id=worker_session_id,
            worker_cgroup=worker_cgroup,
            descendants=descendants,
        )
        worker_process_count = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
        )
        if worker_process_count is None or worker_process_count < 5:
            raise RuntimeError("le cgroup worker ne contient pas les cinq processus attendus")
        supervisor_process_count = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, generation.control_group)
        )
        if supervisor_process_count is None or supervisor_process_count < 1:
            raise RuntimeError("le cgroup superviseur ne contient pas son MainPID")

        report["generation"] = asdict(generation)
        report["detached_descendant_tree"] = {
            "execution_id": execution_id,
            "worker_pid": worker.pid,
            "worker_session_id": worker_session_id,
            "control_group": worker_cgroup,
            "descendant_count": len(tree_identity),
            "descendants": tree_identity,
            "worker_cgroup_processes_before_sigkill": worker_process_count,
        }

        supervisor_start_time = runtime_probe._process_start_time(
            proc_root,
            generation.supervisor_pid,
        )
        if supervisor_start_time != generation.supervisor_start_time_ticks:
            raise RuntimeError("MainPID superviseur modifié avant SIGKILL")
        worker_start_time = runtime_probe._process_start_time(proc_root, worker.pid)
        if worker_start_time != worker.start_time_ticks:
            raise RuntimeError("MainPID worker modifié avant SIGKILL")

        os.kill(generation.supervisor_pid, LINUX_SIGKILL_STATUS)

        supervisor_exit = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=handle.unit_name,
            expected_control_group=generation.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        worker_unit_after_sigkill = runtime_probe._wait_unit_terminated(
            systemctl=systemctl,
            unit_name=worker.unit_name,
            expected_control_group=worker.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        supervisor_gone = runtime_probe._wait_process_exit(
            proc_root,
            generation.supervisor_pid,
            generation.supervisor_start_time_ticks,
            5.0,
        )
        worker_gone = runtime_probe._wait_process_exit(
            proc_root,
            worker.pid,
            worker.start_time_ticks,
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
        worker_cgroup_after = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
        )
        supervisor_cgroup_after = runtime_probe._count_cgroup_processes(
            runtime_probe._cgroup_directory(cgroup_root, generation.control_group)
        )
        cleanup_validation = validate_supervisor_sigkill_cleanup(
            supervisor_exit=supervisor_exit,
            worker_unit=worker_unit_after_sigkill,
            worker_gone=worker_gone,
            descendant_exit_results=descendant_exit_results,
            worker_cgroup_processes=worker_cgroup_after,
            supervisor_cgroup_processes=supervisor_cgroup_after,
        )
        if supervisor_gone is not True:
            raise RuntimeError("le processus MainPID superviseur n'a pas disparu")
        active_units.pop(worker.unit_name, None)
        active_units.pop(handle.unit_name, None)

        sigkill_report: dict[str, object] = {
            "signal": "SIGKILL",
            "supervisor_exit": asdict(supervisor_exit),
            "worker_unit_after_sigkill": asdict(worker_unit_after_sigkill),
            "supervisor_gone": supervisor_gone,
            "worker_gone": worker_gone,
            "detached_descendant_exit_results": descendant_exit_results,
            "all_detached_descendants_gone": all(
                result["gone"] is True for result in descendant_exit_results
            ),
            "worker_cgroup_processes_after_sigkill": worker_cgroup_after,
            "supervisor_cgroup_processes_after_sigkill": supervisor_cgroup_after,
            "cleanup_validation": cleanup_validation,
        }
        report["supervisor_sigkill"] = sigkill_report

        failed_state_cleanup = _reset_failed_units(
            systemctl=systemctl,
            unit_states={
                worker.unit_name: worker_unit_after_sigkill,
                handle.unit_name: supervisor_exit,
            },
        )
        sigkill_report["systemd_failed_state_cleanup"] = failed_state_cleanup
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
                stopped = runtime_probe._run(
                    [systemctl, "--user", "stop", unit_name],
                    timeout=15.0,
                )
                if stopped.returncode != 0:
                    raise RuntimeError(stopped.stderr.strip() or "systemctl stop a échoué")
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

    print("SYSTEMD_SUPERVISOR_SIGKILL_DESCENDANT_TREE_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
