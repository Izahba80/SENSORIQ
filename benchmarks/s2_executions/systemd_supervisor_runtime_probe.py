"""Probe runtime du launcher, du daemon et des unités worker systemd T-008.

La sonde crée uniquement des unités utilisateur temporaires au nom UUID et des workers
dans des unités/cgroups indépendants. Elle vérifie readiness v3, MemoryMax, les dépendances
BindsTo/After, les journaux et le nettoyage après arrêt gracieux ou SIGKILL du daemon.
Aucune unité préexistante ni donnée scientifique n'est modifiée.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import cast

from benchmarks.s2_executions.store import init_db
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.supervisor_rpc import JsonValue, SupervisorRpcResponse
from benchmarks.s2_executions.systemd_supervisor_launcher import (
    SystemdSupervisorHandle,
    SystemdSupervisorLauncher,
)

_POLL_INTERVAL_S = 0.1


@dataclass(frozen=True, slots=True)
class UnitState:
    """État systemd et code de sortie vérifiés hors du launcher."""

    active_state: str
    sub_state: str
    main_pid: int
    control_group: str
    result: str | None
    exec_main_code: int | None
    exec_main_status: int | None
    load_state: str = "loaded"


@dataclass(frozen=True, slots=True)
class WorkerProbe:
    """Identité noyau, unité, mémoire et journal du worker systemd réel."""

    worker_uuid: str
    unit_name: str
    pid: int
    start_time_ticks: int
    control_group: str
    memory_max_bytes: int
    memory_current_bytes: int
    memory_source: str
    log_path: str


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


def _parse_unit_properties(
    output: str,
    *,
    required: set[str] | None = None,
) -> dict[str, str]:
    """Parse systemctl show and optionally validate a caller-selected property set."""
    values: dict[str, str] = {}
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line:
            continue
        name, separator, value = line.partition("=")
        if not separator or not name or name in values:
            raise ValueError(f"sortie systemctl invalide à la ligne {line_number}")
        values[name] = value.strip()
    required_properties = (
        {"ActiveState", "SubState", "MainPID", "ControlGroup"} if required is None else required
    )
    missing = sorted(required_properties - values.keys())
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
            "--all",
            "--property=LoadState",
            "--property=ActiveState",
            "--property=SubState",
            "--property=MainPID",
            "--property=ControlGroup",
            "--property=Result",
            "--property=ExecMainCode",
            "--property=ExecMainStatus",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(f"systemctl show a échoué pour {unit_name}: {result.stderr.strip()}")
    values = _parse_unit_properties(result.stdout, required={"LoadState"})
    load_state = values["LoadState"]
    if load_state == "not-found":
        # systemd may collect an inactive transient unit after an explicit stop.
        # Keep the absence explicit; never invent exit metadata for an unloaded unit.
        return UnitState(
            active_state="",
            sub_state="",
            main_pid=0,
            control_group="",
            result=None,
            exec_main_code=None,
            exec_main_status=None,
            load_state=load_state,
        )
    if load_state != "loaded":
        raise RuntimeError(
            f"unité systemd {unit_name} indisponible : LoadState={load_state!r}"
        )
    required = {"ActiveState", "SubState", "MainPID", "ControlGroup"}
    missing = sorted(required - values.keys())
    if missing:
        raise ValueError(f"propriétés systemctl absentes pour {unit_name} : " + ", ".join(missing))
    try:
        main_pid = int(values["MainPID"], 10)
        exec_main_code = int(values["ExecMainCode"], 10) if values.get("ExecMainCode") else None
        exec_main_status = (
            int(values["ExecMainStatus"], 10) if values.get("ExecMainStatus") else None
        )
    except ValueError as error:
        raise ValueError(f"propriété numérique invalide pour {unit_name}") from error
    if main_pid < 0:
        raise ValueError(f"MainPID négatif pour {unit_name}")
    if (exec_main_code is not None and exec_main_code < 0) or (
        exec_main_status is not None and exec_main_status < 0
    ):
        raise ValueError(f"métadonnée de sortie négative pour {unit_name}")
    return UnitState(
        active_state=values["ActiveState"],
        sub_state=values["SubState"],
        main_pid=main_pid,
        control_group=values["ControlGroup"],
        result=values.get("Result") or None,
        exec_main_code=exec_main_code,
        exec_main_status=exec_main_status,
        load_state=load_state,
    )


def _require_unit_exit_state(
    state: UnitState,
    *,
    scenario: str,
    expected_result: str,
    expected_exec_main_code: int,
    expected_exec_main_status: int,
) -> None:
    """Refuse a runtime probe result unless systemd reports the expected exit."""
    observed = (state.result, state.exec_main_code, state.exec_main_status)
    expected = (expected_result, expected_exec_main_code, expected_exec_main_status)
    if state.load_state != "loaded":
        raise RuntimeError(
            f"métadonnées de sortie systemd indisponibles pour {scenario}: "
            f"LoadState={state.load_state!r}, {observed!r}"
        )
    if any(value is None for value in observed):
        raise RuntimeError(
            f"métadonnées de sortie systemd indisponibles pour {scenario}: {observed!r}"
        )
    if observed != expected:
        raise RuntimeError(
            f"code de sortie inattendu pour {scenario}: "
            f"Result={state.result}, ExecMainCode={state.exec_main_code}, "
            f"ExecMainStatus={state.exec_main_status}; "
            f"attendu Result={expected_result}, "
            f"ExecMainCode={expected_exec_main_code}, "
            f"ExecMainStatus={expected_exec_main_status}"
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
    """Count cgroup processes; return zero only when the cgroup is confirmed absent."""
    try:
        mode = cgroup_directory.lstat().st_mode
    except FileNotFoundError:
        return 0
    except OSError:
        return None
    if not stat.S_ISDIR(mode):
        return None

    count = 0
    pending = [cgroup_directory]
    while pending:
        current = pending.pop()
        try:
            payload = (current / "cgroup.procs").read_text(encoding="ascii")
            children = list(current.iterdir())
        except FileNotFoundError:
            # A vanished cgroup cannot contain processes. A present directory with
            # a missing cgroup.procs is an incomplete inventory and must fail closed.
            try:
                current.lstat()
            except FileNotFoundError:
                if current == cgroup_directory:
                    return 0
                continue
            except OSError:
                return None
            return None
        except OSError:
            return None

        for raw_value in payload.splitlines():
            value = raw_value.strip()
            if not value:
                continue
            if not value.isdecimal():
                return None
            pid = int(value, 10)
            if pid <= 0:
                return None
            count += 1

        for child in children:
            try:
                child_mode = child.lstat().st_mode
            except FileNotFoundError:
                # The child cgroup disappeared after the parent directory was read.
                continue
            except OSError:
                return None
            if stat.S_ISLNK(child_mode):
                return None
            if stat.S_ISDIR(child_mode):
                pending.append(child)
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


def _verify_worker_log_stdio(*, proc_root: Path, worker_pid: int, log_path: Path) -> None:
    """Verify stdout/stderr target the private append-only worker log."""
    try:
        expected = log_path.lstat()
    except OSError as error:
        raise RuntimeError(f"fichier log worker absent ou inaccessible: {log_path}") from error
    if (
        not stat.S_ISREG(expected.st_mode)
        or expected.st_uid != os.geteuid()
        or stat.S_IMODE(expected.st_mode) != 0o600
    ):
        raise RuntimeError("fichier log worker non régulier ou permissions différentes de 0600")

    for descriptor in (1, 2):
        descriptor_path = proc_root / str(worker_pid) / "fd" / str(descriptor)
        descriptor_info_path = proc_root / str(worker_pid) / "fdinfo" / str(descriptor)
        try:
            observed = descriptor_path.stat()
            descriptor_info = descriptor_info_path.read_text(encoding="ascii")
        except OSError as error:
            raise RuntimeError(
                f"impossible de vérifier fd {descriptor} du worker {worker_pid}"
            ) from error

        if not stat.S_ISREG(observed.st_mode):
            raise RuntimeError(f"fd {descriptor} du worker ne pointe pas vers un fichier régulier")
        if (observed.st_dev, observed.st_ino) != (expected.st_dev, expected.st_ino):
            raise RuntimeError(f"fd {descriptor} du worker ne pointe pas vers son log_path")

        flags_value = next(
            (
                line.partition(":")[2].strip()
                for line in descriptor_info.splitlines()
                if line.partition(":")[0] == "flags"
            ),
            None,
        )
        if flags_value is None:
            raise RuntimeError(f"flags fdinfo absents pour fd {descriptor} du worker")
        try:
            descriptor_flags = int(flags_value, 8)
        except ValueError as error:
            raise RuntimeError(f"flags fdinfo invalides pour fd {descriptor} du worker") from error

        # Linux /proc/<pid>/fdinfo reports open flags in octal.
        if (descriptor_flags & 0o2000) == 0:
            raise RuntimeError(f"fd {descriptor} du worker n'est pas ouvert en append")
        if (descriptor_flags & 0o3) != 0o1:
            raise RuntimeError(f"fd {descriptor} du worker n'est pas ouvert en écriture")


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
        if last_state.load_state == "not-found":
            # A transient unit may be unloaded after stop. Its expected cgroup
            # must nevertheless be independently confirmed empty or absent.
            directory = _cgroup_directory(cgroup_root, expected_control_group)
            if _count_cgroup_processes(directory) == 0:
                return UnitState(
                    active_state="",
                    sub_state="",
                    main_pid=0,
                    control_group=expected_control_group,
                    result=None,
                    exec_main_code=None,
                    exec_main_status=None,
                    load_state="not-found",
                )
        elif (
            last_state.load_state == "loaded"
            and last_state.active_state in {"inactive", "failed"}
            and last_state.main_pid == 0
        ):
            control_group = last_state.control_group or expected_control_group
            directory = _cgroup_directory(cgroup_root, control_group)
            if _count_cgroup_processes(directory) == 0:
                return last_state
        time.sleep(_POLL_INTERVAL_S)
    detail = asdict(last_state) if last_state is not None else "aucun état systemd lisible"
    raise TimeoutError(
        f"unité {unit_name} non terminée ou cgroup non vide après {timeout:.1f}s: {detail}"
    )


def _wait_unit_exited(
    *,
    systemctl: str,
    unit_name: str,
    expected_control_group: str,
    cgroup_root: Path,
    timeout: float,
) -> UnitState:
    """Wait for a retained service whose MainPID exited but unit remains active."""
    deadline = time.monotonic() + timeout
    last_state: UnitState | None = None
    while time.monotonic() < deadline:
        last_state = _unit_state(systemctl, unit_name)
        if (
            last_state.load_state == "loaded"
            and last_state.active_state == "active"
            and last_state.sub_state == "exited"
            and last_state.main_pid == 0
        ):
            control_group = last_state.control_group or expected_control_group
            directory = _cgroup_directory(cgroup_root, control_group)
            if _count_cgroup_processes(directory) == 0:
                return last_state
        time.sleep(_POLL_INTERVAL_S)
    detail = asdict(last_state) if last_state is not None else "aucun état systemd lisible"
    raise TimeoutError(f"unité {unit_name} sans sortie retenue après {timeout:.1f}s: {detail}")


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
    cgroup_root: Path,
    active_units: dict[str, str],
    worker_memory_max_bytes: int,
) -> tuple[SystemdSupervisorHandle, GenerationProbe]:
    """Démarre le daemon réel et un worker systemd indépendant via Supervisor.spawn()."""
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
        worker_backend_mode="systemd",
        systemd_worker_memory_max_bytes=worker_memory_max_bytes,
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
    memory_source = worker_result.get("memory_source")
    if not isinstance(worker_uuid, str) or type(worker_pid) is not int or worker_pid <= 1:
        raise RuntimeError("le RPC spawn_worker n'a pas retourné une identité valide")
    if worker_result.get("alive") is not True:
        raise RuntimeError("le RPC spawn_worker ne confirme pas un worker vivant")
    if memory_source != "cgroup_memory_current":
        raise RuntimeError(f"source mémoire worker inattendue: {memory_source!r}")

    worker_start_time = _process_start_time(proc_root, worker_pid)
    if worker_start_time is None:
        raise RuntimeError("le processus worker a disparu immédiatement après spawn")
    worker_unit = worker_unit_name(handle.generation_id, worker_uuid)
    if (
        worker_result.get("generation_id") != handle.generation_id
        or worker_result.get("supervisor_unit_name") != handle.unit_name
        or worker_result.get("unit_name") != worker_unit
        or worker_result.get("main_pid") != worker_pid
    ):
        raise RuntimeError("le DTO RPC ne conserve pas l'identité complète du worker systemd")
    worker_dto_cgroup = worker_result.get("control_group")
    if not isinstance(worker_dto_cgroup, str) or not worker_dto_cgroup.startswith("/"):
        raise RuntimeError("le DTO RPC ne fournit pas un ControlGroup worker valide")
    worker_show = _run(
        [
            launcher.systemctl,
            "--user",
            "show",
            worker_unit,
            "--no-pager",
            "--property=ActiveState",
            "--property=SubState",
            "--property=MainPID",
            "--property=ControlGroup",
            "--property=MemoryMax",
            "--property=MemorySwapMax",
            "--property=KillMode",
            "--property=BindsTo",
            "--property=After",
            "--property=StandardOutput",
            "--property=StandardError",
        ]
    )
    if worker_show.returncode != 0:
        raise RuntimeError(
            f"systemctl show a échoué pour {worker_unit}: {worker_show.stderr.strip()}"
        )
    worker_properties = _parse_unit_properties(worker_show.stdout)
    required_properties = {
        "ActiveState",
        "SubState",
        "MainPID",
        "ControlGroup",
        "MemoryMax",
        "MemorySwapMax",
        "KillMode",
        "BindsTo",
        "After",
        "StandardOutput",
        "StandardError",
    }
    missing_properties = sorted(required_properties - worker_properties.keys())
    if missing_properties:
        raise RuntimeError("propriétés systemd worker absentes: " + ", ".join(missing_properties))
    try:
        worker_main_pid = int(worker_properties["MainPID"], 10)
        actual_memory_max = int(worker_properties["MemoryMax"], 10)
    except ValueError as error:
        raise RuntimeError("MainPID/MemoryMax invalide pour l'unité worker") from error
    worker_cgroup = worker_properties["ControlGroup"]
    if worker_dto_cgroup != worker_cgroup:
        raise RuntimeError("ControlGroup du DTO RPC différent de celui rapporté par systemd")
    if (
        worker_properties["ActiveState"] != "active"
        or worker_properties["SubState"] not in {"running", "start"}
        or worker_main_pid != worker_pid
    ):
        raise RuntimeError(
            f"unité worker inattendue: {worker_properties['ActiveState']}/"
            f"{worker_properties['SubState']} MainPID={worker_main_pid} PID={worker_pid}"
        )
    if actual_memory_max != worker_memory_max_bytes:
        raise RuntimeError(
            f"MemoryMax worker inattendu: {actual_memory_max} != {worker_memory_max_bytes}"
        )
    if worker_properties["MemorySwapMax"] != "0":
        raise RuntimeError("MemorySwapMax worker doit être égal à zéro")
    if worker_properties["KillMode"] != "control-group":
        raise RuntimeError("KillMode worker doit être control-group")
    if handle.unit_name not in worker_properties["BindsTo"].split():
        raise RuntimeError("l'unité worker ne déclare pas BindsTo vers le daemon")
    if handle.unit_name not in worker_properties["After"].split():
        raise RuntimeError("l'unité worker ne déclare pas After vers le daemon")
    log_path = workdir / f"{worker_uuid}.log"
    # systemd 255 exposes only the output mode through StandardOutput/Error.
    # Verify the actual target independently through the live process descriptors.
    if worker_properties["StandardOutput"] != "append":
        raise RuntimeError("StandardOutput worker doit être en mode append")
    if worker_properties["StandardError"] != "append":
        raise RuntimeError("StandardError worker doit être en mode append")
    _verify_worker_log_stdio(
        proc_root=proc_root,
        worker_pid=worker_pid,
        log_path=log_path,
    )
    if not worker_cgroup or worker_cgroup == handle.identity.control_group:
        raise RuntimeError("le worker doit posséder un cgroup distinct de celui du daemon")
    process_cgroup = _process_cgroup(proc_root, worker_pid)
    if process_cgroup != worker_cgroup:
        raise RuntimeError(
            "le PID worker n'appartient pas à son cgroup systemd dédié "
            f"(proc={process_cgroup!r}, unit={worker_cgroup!r})"
        )
    worker_cgroup_directory = _cgroup_directory(cgroup_root, worker_cgroup)
    worker_process_count = _count_cgroup_processes(worker_cgroup_directory)
    if worker_process_count is None:
        raise RuntimeError("inventaire du cgroup worker indéterminé")
    if worker_process_count < 1:
        raise RuntimeError("le cgroup worker ne contient aucun processus actif")
    try:
        memory_current_bytes = int(
            (worker_cgroup_directory / "memory.current").read_text(encoding="ascii").strip()
        )
    except (OSError, ValueError) as error:
        raise RuntimeError("lecture memory.current du worker impossible") from error
    if memory_current_bytes <= 0:
        raise RuntimeError("memory.current worker doit être strictement positif")
    return handle, GenerationProbe(
        generation_id=handle.generation_id,
        unit_name=handle.unit_name,
        supervisor_pid=handle.identity.main_pid,
        supervisor_start_time_ticks=handle.identity.process_start_time_ticks,
        control_group=handle.identity.control_group,
        initial_status=status,
        worker=WorkerProbe(
            worker_uuid=worker_uuid,
            unit_name=worker_unit,
            pid=worker_pid,
            start_time_ticks=worker_start_time,
            control_group=worker_cgroup,
            memory_max_bytes=actual_memory_max,
            memory_current_bytes=memory_current_bytes,
            memory_source=memory_source,
            log_path=str(log_path),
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
        retain_exit_metadata=True,
    )
    active_units: dict[str, str] = {}
    exit_code = 1

    try:
        worker_memory_max_bytes = 512 * 1024 * 1024
        normal_handle, normal = _start_generation(
            label="normal",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=worker_memory_max_bytes,
        )
        worker_before_stop = (
            _process_start_time(proc_root, normal.worker.pid) == normal.worker.start_time_ticks
        )
        if not worker_before_stop:
            raise RuntimeError("le worker n'est pas vivant avant l'arrêt gracieux")

        shutdown_result = _require_result(normal_handle.call("shutdown"), "shutdown")
        if shutdown_result != {
            "accepted": True,
            "generation_id": normal.generation_id,
        }:
            raise RuntimeError("réponse shutdown du daemon Supervisor inattendue")
        normal_exit_state = _wait_unit_exited(
            systemctl=systemctl,
            unit_name=normal_handle.unit_name,
            expected_control_group=normal.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        _require_unit_exit_state(
            normal_exit_state,
            scenario="arrêt normal du superviseur",
            expected_result="success",
            expected_exec_main_code=1,
            expected_exec_main_status=0,
        )
        normal_stop = _run(
            [systemctl, "--user", "stop", normal_handle.unit_name],
            timeout=20.0,
        )
        if normal_stop.returncode != 0:
            raise RuntimeError(
                f"systemctl stop a échoué pour {normal_handle.unit_name}: "
                f"{normal_stop.stderr.strip()}"
            )
        normal_state = _wait_unit_terminated(
            systemctl=systemctl,
            unit_name=normal_handle.unit_name,
            expected_control_group=normal.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        normal_worker_state = _wait_unit_terminated(
            systemctl=systemctl,
            unit_name=normal.worker.unit_name,
            expected_control_group=normal.worker.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        normal_result = asdict(normal)
        normal_result["worker_alive_before_shutdown"] = worker_before_stop
        normal_result["unit_exit_metadata"] = asdict(normal_exit_state)
        normal_result["unit_after_stop"] = asdict(normal_state)
        normal_result["worker_unit_after_stop"] = asdict(normal_worker_state)
        normal_result["worker_cgroup_processes_after_stop"] = _count_cgroup_processes(
            _cgroup_directory(cgroup_root, normal.worker.control_group)
        )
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
        if (
            normal_result["supervisor_gone"] is not True
            or normal_result["worker_gone"] is not True
            or normal_worker_state.main_pid != 0
            or normal_result["worker_cgroup_processes_after_stop"] != 0
        ):
            raise RuntimeError(
                "l'arrêt gracieux n'a pas supprimé le daemon et l'unité worker indépendante"
            )
        active_units.pop(normal_handle.unit_name, None)
        report["normal_shutdown"] = normal_result

        killed_handle, killed = _start_generation(
            label="supervisor-sigkill",
            temporary_root=temporary_root,
            runtime_directory=runtime_directory,
            launcher=launcher,
            proc_root=proc_root,
            cgroup_root=cgroup_root,
            active_units=active_units,
            worker_memory_max_bytes=worker_memory_max_bytes,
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
        _require_unit_exit_state(
            killed_state,
            scenario="SIGKILL du superviseur",
            expected_result="signal",
            expected_exec_main_code=2,
            expected_exec_main_status=9,
        )
        killed_worker_state = _wait_unit_terminated(
            systemctl=systemctl,
            unit_name=killed.worker.unit_name,
            expected_control_group=killed.worker.control_group,
            cgroup_root=cgroup_root,
            timeout=20.0,
        )
        killed_result = asdict(killed)
        killed_result["worker_alive_before_sigkill"] = worker_before_kill
        killed_result["unit_after_sigkill"] = asdict(killed_state)
        killed_result["worker_unit_after_sigkill"] = asdict(killed_worker_state)
        killed_result["worker_cgroup_processes_after_sigkill"] = _count_cgroup_processes(
            _cgroup_directory(cgroup_root, killed.worker.control_group)
        )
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
        if (
            killed_result["supervisor_gone"] is not True
            or killed_result["worker_gone"] is not True
            or killed_worker_state.main_pid != 0
            or killed_result["worker_cgroup_processes_after_sigkill"] != 0
        ):
            raise RuntimeError(
                "SIGKILL du MainPID n'a pas supprimé le worker de son unité indépendante"
            )
        reset_result = _run(
            [systemctl, "--user", "reset-failed", killed_handle.unit_name],
            timeout=8.0,
        )
        if reset_result.returncode != 0:
            raise RuntimeError(
                f"systemctl reset-failed a échoué pour {killed_handle.unit_name}: "
                f"{reset_result.stderr.strip()}"
            )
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
