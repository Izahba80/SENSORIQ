"""Probe runtime du vrai launcher systemd et du daemon Supervisor T-008.

La sonde crée uniquement des unités utilisateur temporaires au nom UUID, une base SQLite
temporaire et un worker de test. Elle vérifie le RPC du daemon, l'arrêt gracieux, puis la
mort SIGKILL du MainPID et la disparition du worker/cgroup. Aucune unité préexistante
ni donnée scientifique n'est modifiée.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from benchmarks.s2_executions.store import init_db
from benchmarks.s2_executions.supervisor_rpc import JsonValue, SupervisorRpcResponse
from benchmarks.s2_executions.systemd_supervisor_launcher import (
    SystemdSupervisorHandle,
    SystemdSupervisorLauncher,
)

_POLL_INTERVAL_S = 0.1


@dataclass(frozen=True, slots=True)
class UnitState:
    """État systemd minimal utilisé comme preuve externe au launcher."""

    active_state: str
    sub_state: str
    main_pid: int
    control_group: str


@dataclass(frozen=True, slots=True)
class WorkerProbe:
    """Identité noyau du worker de test démarré par le vrai Supervisor."""

    worker_uuid: str
    pid: int
    start_time_ticks: int
    control_group: str


@dataclass(frozen=True, slots=True)
class GenerationProbe:
    """Résultats indépendants du launcher pour une génération Supervisor."""

    generation_id: str
    unit_name: str
    supervisor_pid: int
    supervisor_start_time_ticks: int
    control_group: str
    initial_status: dict[str, JsonValue]
    worker: WorkerProbe


def _run(
    arguments: list[str],
    *,
    timeout: float = 8.0,
) -> subprocess.CompletedProcess[str]:
    """Exécute une commande système avec argv explicite et délai borné."""
    return subprocess.run(  # noqa: S603
        arguments,
        check=False,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _parse_unit_properties(output: str) -> dict[str, str]:
    """Parse systemctl show sans dépendre de l'ordre des propriétés."""
    values: dict[str, str] = {}
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line:
            continue
        name, separator, value = line.partition("=")
        if not separator or not name or name in values:
            raise ValueError(f"sortie systemctl invalide à la ligne {line_number}")
        values[name] = value.strip()
    required = {"ActiveState", "SubState", "MainPID", "ControlGroup"}
    missing = sorted(required - values.keys())
    if missing:
        raise ValueError("propriétés systemctl absentes : " + ", ".join(missing))
    return values


def _unit_state(systemctl: str, unit_name: str) -> UnitState:
    """Relit l'état de l'unité sans réutiliser le snapshot du launcher."""
    result = _run(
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
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"systemctl show a échoué pour {unit_name}: {result.stderr.strip()}"
        )
    values = _parse_unit_properties(result.stdout)
    try:
        main_pid = int(values["MainPID"], 10)
    except ValueError as error:
        raise ValueError(f"MainPID invalide pour {unit_name}") from error
    if main_pid < 0:
        raise ValueError(f"MainPID négatif pour {unit_name}")
    return UnitState(
        active_state=values["ActiveState"],
        sub_state=values["SubState"],
        main_pid=main_pid,
        control_group=values["ControlGroup"],
    )


def _cgroup_directory(cgroup_root: Path, control_group: str) -> Path:
    """Résout un ControlGroup v2 sans permettre de sortir de la racine cgroup."""
    components = control_group.split("/")
    if (
        not control_group.startswith("/")
        or control_group == "/"
        or any(part in {"", ".", ".."} for part in components[1:])
    ):
        raise ValueError("ControlGroup invalide")
    root = cgroup_root.resolve()
    candidate = (root / Path(*components[1:])).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError("ControlGroup hors de la racine cgroup")
    return candidate


def _count_cgroup_processes(cgroup_directory: Path) -> int | None:
    """Compte récursivement les PID ; None signifie que l'inventaire est incertain."""
    if not cgroup_directory.exists():
        return 0
    count = 0
    pending = [cgroup_directory]
    while pending:
        current = pending.pop()
        try:
            payload = (current / "cgroup.procs").read_text(encoding="ascii")
            children = [
                entry
                for entry in current.iterdir()
                if entry.is_dir() and not entry.is_symlink()
            ]
        except FileNotFoundError:
            continue
        except OSError:
            return None
        for value in payload.splitlines():
            if not value:
                continue
            if not value.isdecimal():
                return None
            count += 1
        pending.extend(children)
    return count


def _parse_proc_stat(payload: str) -> tuple[str, int]:
    """Extrait état/starttime sans être trompé par les parenthèses du champ comm."""
    closing_parenthesis = payload.rfind(")")
    if closing_parenthesis < 0:
        raise ValueError("/proc/<pid>/stat invalide")
    fields = payload[closing_parenthesis + 1 :].strip().split()
    if len(fields) <= 19:
        raise ValueError("/proc/<pid>/stat incomplet")
    try:
        return fields[0], int(fields[19], 10)
    except ValueError as error:
        raise ValueError("/proc/<pid>/stat contient un starttime invalide") from error


def _process_start_time(proc_root: Path, pid: int) -> int | None:
    """Retourne starttime ; None signifie processus absent ou zombie."""
    try:
        payload = (proc_root / str(pid) / "stat").read_text(encoding="ascii")
    except (FileNotFoundError, ProcessLookupError):
        return None
    state, start_time = _parse_proc_stat(payload)
    if state in {"Z", "X"}:
        return None
    if start_time <= 0:
        raise ValueError(f"starttime invalide pour le PID {pid}")
    return start_time


def _process_cgroup(proc_root: Path, pid: int) -> str | None:
    """Retourne l'unique cgroup v2 unifié du processus."""
    try:
        lines = (proc_root / str(pid) / "cgroup").read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, ProcessLookupError):
        return None
    groups = [line[3:] for line in lines if line.startswith("0::")]
    if len(groups) != 1 or not groups[0].startswith("/"):
        return None
    return groups[0]


def _wait_until(predicate: Callable[[], bool], timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(_POLL_INTERVAL_S)
    return predicate()


def _wait_process_exit(proc_root: Path, pid: int, start_time: int, timeout: float) -> bool:
    """Atteste la disparition du processus d'origine sans confondre une réutilisation PID."""
    return _wait_until(
        lambda: _process_start_time(proc_root, pid) != start_time,
        timeout,
    )


def _wait_unit_terminated(
    *,
    systemctl: str,
    unit_name: str,
    expected_control_group: str,
    cgroup_root: Path,
    timeout: float,
) -> UnitState:
    """Attend état terminal, MainPID=0 et cgroup vide."""
    deadline = time.monotonic() + timeout
    last_state: UnitState | None = None
    while time.monotonic() < deadline:
        last_state = _unit_state(systemctl, unit_name)
        if last_state.active_state in {"inactive", "failed"} and last_state.main_pid == 0:
            control_group = last_state.control_group or expected_control_group
            directory = _cgroup_directory(cgroup_root, control_group)
            if _count_cgroup_processes(directory) == 0:
                return last_state
        time.sleep(_POLL_INTERVAL_S)
    detail = asdict(last_state) if last_state is not None else "aucun état systemd lisible"
    raise TimeoutError(
        f"unité {unit_name} non terminée ou cgroup non vide après {timeout:.1f}s: {detail}"
    )


def _require_result(
    response: SupervisorRpcResponse,
    operation: str,
) -> dict[str, JsonValue]:
    if response.error is not None:
        raise RuntimeError(f"RPC {operation} refusé: {response.error.code}")
    if not isinstance(response.result, dict):
        raise RuntimeError(f"réponse RPC {operation} invalide")
    return cast(dict[str, JsonValue], response.result)


def _start_generation(
    *,
    label: str,
    temporary_root: Path,
    runtime_directory: Path,
    launcher: SystemdSupervisorLauncher,
    proc_root: Path,
    active_units: dict[str, str],
) -> tuple[SystemdSupervisorHandle, GenerationProbe]:
    """Démarre le daemon réel, vérifie RPC et démarre un worker Popen de test."""
    database = temporary_root / f"{label}.sqlite"
    workdir = temporary_root / f"{label}-work"
    workdir.mkdir(mode=0o700)
    init_db(database)

    handle = launcher.start(
        db=database,
        workdir=workdir,
        runtime_dir=runtime_directory,
        sample_ms=100,
        synchronous="NORMAL",
    )
    active_units[handle.unit_name] = handle.identity.control_group

    ping = _require_result(handle.call("ping"), "ping")
    if ping != {"ok": True, "generation_id": handle.generation_id}:
        raise RuntimeError("réponse ping du daemon Supervisor inattendue")

    status = _require_result(handle.call("status"), "status")
    if status.get("generation_id") != handle.generation_id:
        raise RuntimeError("status appartient à une autre génération")
    if status.get("worker_count") != 0 or status.get("shutdown_requested") is not False:
        raise RuntimeError("état initial du Supervisor inattendu")

    worker_result = _require_result(
        handle.call(
            "spawn_worker",
            {
                "worker_label": f"runtime-probe-{label}",
                "max_jobs": 1,
                "idle_exit": 300,
                "heartbeat_s": 0.5,
                "poll_ms": 20,
                "cancel_poll_ms": 100,
                "die_with_parent": False,
            },
        ),
        "spawn_worker",
    )
    worker_uuid = worker_result.get("worker_uuid")
    worker_pid = worker_result.get("pid")
    if not isinstance(worker_uuid, str) or type(worker_pid) is not int or worker_pid <= 1:
        raise RuntimeError("le RPC spawn_worker n'a pas retourné une identité valide")

    worker_start_time = _process_start_time(proc_root, worker_pid)
    if worker_start_time is None:
        raise RuntimeError("le processus worker a disparu immédiatement après spawn")
    worker_cgroup = _process_cgroup(proc_root, worker_pid)
    if worker_cgroup != handle.identity.control_group:
        raise RuntimeError(
            "le worker n'appartient pas au cgroup du daemon "
            f"(worker={worker_cgroup!r}, daemon={handle.identity.control_group!r})"
        )

    return handle, GenerationProbe(
        generation_id=handle.generation_id,
        unit_name=handle.unit_name,
        supervisor_pid=handle.identity.main_pid,
        supervisor_start_time_ticks=handle.identity.process_start_time_ticks,
        control_group=handle.identity.control_group,
        initial_status=status,
        worker=WorkerProbe(
            worker_uuid=worker_uuid,
            pid=worker_pid,
            start_time_ticks=worker_start_time,
            control_group=worker_cgroup,
        ),
    )


def _preflight() -> tuple[bool, str, Path | None]:
    if not sys.platform.startswith("linux"):
        return False, "Linux/systemd est requis", None
    if not Path("/sys/fs/cgroup/cgroup.controllers").is_file():
        return False, "cgroup v2 unifié indisponible", None
    runtime_value = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime_value:
        return False, "XDG_RUNTIME_DIR n'est pas défini", None
    runtime_directory = Path(runtime_value).expanduser().resolve()
    systemctl = shutil.which("systemctl")
    if systemctl is None or shutil.which("systemd-run") is None:
        return False, "systemctl et systemd-run sont requis", runtime_directory
    try:
        manager = _run([systemctl, "--user", "is-system-running"], timeout=8.0)
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"gestionnaire systemd utilisateur inaccessible: {error}", runtime_directory
    if manager.returncode not in {0, 1}:
        return (
            False,
            "gestionnaire systemd utilisateur indisponible: " + manager.stderr.strip(),
            runtime_directory,
        )
    return True, "prérequis Linux/systemd disponibles", runtime_directory


def main() -> int:
    """Exécute les scénarios normal-stop et SIGKILL sur deux générations isolées."""
    available, reason, runtime_directory = _preflight()
    report: dict[str, object] = {
        "result": "not_available" if not available else "failure",
        "environment": "wsl2" if os.environ.get("WSL_INTEROP") else "linux",
        "manager": "user",
        "preflight": reason,
        "normal_shutdown": {},
        "supervisor_sigkill": {},
        "cleanup_errors": [],
    }
    if not available or runtime_directory is None:
        print("SYSTEMD_SUPERVISOR_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    systemctl = shutil.which("systemctl")
    if systemctl is None:
        report["result"] = "not_available"
        print("SYSTEMD_SUPERVISOR_RUNTIME_PROBE")
        print(json.dumps(report, indent=2, sort_keys=True))
        return 2

    temporary_root = Path(tempfile.mkdtemp(prefix="sensoriq-supervisor-runtime-"))
    os.chmod(temporary_root, 0o700)
    cgroup_root = Path("/sys/fs/cgroup")
    proc_root = Path("/proc")
    launcher = SystemdSupervisorLauncher(
        systemctl=systemctl,
        startup_timeout_s=25.0,
        shutdown_timeout_s=20.0,
        command_timeout_s=8.0,
    )
    active_units: dict[str, str] = {}
    exit_code = 1

    try:
        normal_handle, normal = _start_generation(
            label="normal",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            active_units=active_units,
        )
        worker_before_stop = (
            _process_start_time(proc_root, normal.worker.pid) == normal.worker.start_time_ticks
        )
        if not worker_before_stop:
            raise RuntimeError("le worker n'est pas vivant avant l'arrêt gracieux")

        normal_handle.stop()
        normal_state = _wait_unit_terminated(
            systemctl=systemctl,
            unit_name=normal_handle.unit_name,
            expected_control_group=normal.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        normal_result = asdict(normal)
        normal_result["worker_alive_before_shutdown"] = worker_before_stop
        normal_result["unit_after_stop"] = asdict(normal_state)
        normal_result["supervisor_gone"] = _wait_process_exit(
            proc_root,
            normal.supervisor_pid,
            normal.supervisor_start_time_ticks,
            5.0,
        )
        normal_result["worker_gone"] = _wait_process_exit(
            proc_root,
            normal.worker.pid,
            normal.worker.start_time_ticks,
            5.0,
        )
        if normal_result["supervisor_gone"] is not True or normal_result["worker_gone"] is not True:
            raise RuntimeError("l'arrêt gracieux n'a pas supprimé le daemon et le worker")
        active_units.pop(normal_handle.unit_name, None)
        report["normal_shutdown"] = normal_result

        killed_handle, killed = _start_generation(
            label="supervisor-sigkill",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            active_units=active_units,
        )
        if killed.generation_id == normal.generation_id:
            raise RuntimeError("deux démarrages ont réutilisé la même génération")
        worker_before_kill = (
            _process_start_time(proc_root, killed.worker.pid) == killed.worker.start_time_ticks
        )
        if not worker_before_kill:
            raise RuntimeError("le worker n'est pas vivant avant SIGKILL")

        current_start = _process_start_time(proc_root, killed.supervisor_pid)
        if current_start != killed.supervisor_start_time_ticks:
            raise RuntimeError("MainPID modifié avant SIGKILL")
        os.kill(killed.supervisor_pid, signal.SIGKILL)

        killed_state = _wait_unit_terminated(
            systemctl=systemctl,
            unit_name=killed_handle.unit_name,
            expected_control_group=killed.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        killed_result = asdict(killed)
        killed_result["worker_alive_before_sigkill"] = worker_before_kill
        killed_result["unit_after_sigkill"] = asdict(killed_state)
        killed_result["supervisor_gone"] = _wait_process_exit(
            proc_root,
            killed.supervisor_pid,
            killed.supervisor_start_time_ticks,
            5.0,
        )
        killed_result["worker_gone"] = _wait_process_exit(
            proc_root,
            killed.worker.pid,
            killed.worker.start_time_ticks,
            5.0,
        )
        if killed_result["supervisor_gone"] is not True or killed_result["worker_gone"] is not True:
            raise RuntimeError("SIGKILL du MainPID n'a pas supprimé le worker du cgroup")
        active_units.pop(killed_handle.unit_name, None)
        report["supervisor_sigkill"] = killed_result
        report["result"] = "success"
        exit_code = 0

    except Exception as error:
        report["result"] = "failure"
        report["reason"] = f"{type(error).__name__}: {error}"
    finally:
        cleanup_errors = cast(list[str], report["cleanup_errors"])
        for unit_name, control_group in list(active_units.items()):
            try:
                _run([systemctl, "--user", "stop", unit_name], timeout=15.0)
                _wait_unit_terminated(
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

    print("SYSTEMD_SUPERVISOR_RUNTIME_PROBE")
    print(json.dumps(report, indent=2, sort_keys=True))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
