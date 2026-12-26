"""Helpers for the real systemd multi-worker runtime probe."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.supervisor_rpc import JsonValue
from benchmarks.s2_executions.systemd_supervisor_launcher import (
    SystemdSupervisorHandle,
    SystemdSupervisorLauncher,
)
from benchmarks.s2_executions.systemd_supervisor_runtime_probe import WorkerProbe


def worker_identity(
    result: dict[str, JsonValue],
    *,
    generation_id: str,
    supervisor_unit: str,
) -> tuple[str, int, str, str, str]:
    """Validate the identity fields returned by the real spawn_worker RPC."""
    worker_uuid = result.get("worker_uuid")
    worker_pid = result.get("pid")
    memory_source = result.get("memory_source")
    worker_control_group = result.get("control_group")

    if (
        not isinstance(worker_uuid, str)
        or len(worker_uuid) != 32
        or any(character not in "0123456789abcdef" for character in worker_uuid)
    ):
        raise RuntimeError("le RPC spawn_worker n'a pas retourné un UUID worker valide")
    expected_unit = worker_unit_name(generation_id, worker_uuid)
    if type(worker_pid) is not int or worker_pid <= 1:
        raise RuntimeError("le RPC spawn_worker n'a pas retourné un PID worker valide")
    if result.get("generation_id") != generation_id:
        raise RuntimeError("le DTO worker appartient à une autre génération")
    if result.get("supervisor_unit_name") != supervisor_unit:
        raise RuntimeError("le DTO worker désigne une autre unité superviseur")
    if result.get("unit_name") != expected_unit:
        raise RuntimeError("le DTO worker désigne une unité systemd inattendue")
    if result.get("main_pid") != worker_pid:
        raise RuntimeError("MainPID du DTO worker différent du PID annoncé")
    if (
        not isinstance(worker_control_group, str)
        or not worker_control_group.startswith("/")
        or worker_control_group == "/"
        or any(part in {"", ".", ".."} for part in worker_control_group.split("/")[1:])
    ):
        raise RuntimeError("le DTO RPC ne fournit pas un ControlGroup worker valide")
    if result.get("alive") is not True:
        raise RuntimeError("le RPC spawn_worker ne confirme pas un worker vivant")
    if not isinstance(memory_source, str) or memory_source != "cgroup_memory_current":
        raise RuntimeError(f"source mémoire worker inattendue: {memory_source!r}")

    return worker_uuid, worker_pid, expected_unit, worker_control_group, memory_source


def spawn_worker(
    handle: SystemdSupervisorHandle,
    *,
    label: str,
    launcher: SystemdSupervisorLauncher,
    workdir: Path,
    proc_root: Path,
    cgroup_root: Path,
    memory_max_bytes: int,
    register_unit: Callable[[str, str], None] | None = None,
) -> WorkerProbe:
    """Create and independently verify a worker through Supervisor RPC."""
    result = runtime_probe._require_result(
        handle.call(
            "spawn_worker",
            {
                "worker_label": label,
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
    worker_uuid, worker_pid, unit_name, control_group, memory_source = worker_identity(
        result,
        generation_id=handle.generation_id,
        supervisor_unit=handle.unit_name,
    )
    # Register immediately after receiving a trusted unit/cgroup identity so a
    # later verification failure still leaves enough information for cleanup.
    if register_unit is not None:
        register_unit(unit_name, control_group)
    start_time = runtime_probe._process_start_time(proc_root, worker_pid)
    if start_time is None:
        raise RuntimeError("le processus worker a disparu immédiatement après spawn")

    shown = runtime_probe._run(
        [
            launcher.systemctl,
            "--user",
            "show",
            unit_name,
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
    if shown.returncode != 0:
        raise RuntimeError(f"systemctl show a échoué pour {unit_name}: {shown.stderr.strip()}")
    properties = runtime_probe._parse_unit_properties(shown.stdout)
    required = {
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
    missing = sorted(required - properties.keys())
    if missing:
        raise RuntimeError("propriétés systemd worker absentes: " + ", ".join(missing))

    try:
        main_pid = int(properties["MainPID"], 10)
        actual_memory_max = int(properties["MemoryMax"], 10)
    except ValueError as error:
        raise RuntimeError("MainPID/MemoryMax invalide pour l'unité worker") from error

    if (
        properties["ActiveState"] != "active"
        or properties["SubState"] not in {"running", "start"}
        or main_pid != worker_pid
    ):
        raise RuntimeError(
            f"unité worker inattendue: {properties['ActiveState']}/"
            f"{properties['SubState']} MainPID={main_pid} PID={worker_pid}"
        )
    if properties["ControlGroup"] != control_group:
        raise RuntimeError("ControlGroup du DTO différent de celui rapporté par systemd")
    if actual_memory_max != memory_max_bytes:
        raise RuntimeError(f"MemoryMax worker inattendu: {actual_memory_max} != {memory_max_bytes}")
    if properties["MemorySwapMax"] != "0":
        raise RuntimeError("MemorySwapMax worker doit être égal à zéro")
    if properties["KillMode"] != "control-group":
        raise RuntimeError("KillMode worker doit être control-group")
    if handle.unit_name not in properties["BindsTo"].split():
        raise RuntimeError("l'unité worker ne déclare pas BindsTo vers le daemon")
    if handle.unit_name not in properties["After"].split():
        raise RuntimeError("l'unité worker ne déclare pas After vers le daemon")
    if properties["StandardOutput"] != "append" or properties["StandardError"] != "append":
        raise RuntimeError("stdout/stderr worker doivent utiliser le mode append")

    log_path = workdir / f"{worker_uuid}.log"
    runtime_probe._verify_worker_log_stdio(
        proc_root=proc_root,
        worker_pid=worker_pid,
        log_path=log_path,
    )
    if control_group == handle.identity.control_group:
        raise RuntimeError("le worker doit posséder un cgroup distinct de celui du daemon")
    if runtime_probe._process_cgroup(proc_root, worker_pid) != control_group:
        raise RuntimeError("le PID worker n'appartient pas à son cgroup systemd dédié")

    cgroup_directory = runtime_probe._cgroup_directory(cgroup_root, control_group)
    process_count = runtime_probe._count_cgroup_processes(cgroup_directory)
    if process_count is None or process_count < 1:
        raise RuntimeError("inventaire du cgroup worker absent ou indéterminé")
    try:
        memory_current = int(
            (cgroup_directory / "memory.current").read_text(encoding="ascii").strip()
        )
    except (OSError, ValueError) as error:
        raise RuntimeError("lecture memory.current du worker impossible") from error
    if memory_current <= 0:
        raise RuntimeError("memory.current worker doit être strictement positif")

    return WorkerProbe(
        worker_uuid=worker_uuid,
        unit_name=unit_name,
        pid=worker_pid,
        start_time_ticks=start_time,
        control_group=control_group,
        memory_max_bytes=actual_memory_max,
        memory_current_bytes=memory_current,
        memory_source=memory_source,
        log_path=str(log_path),
    )


def spawn_workers_concurrently(
    generation_id: str,
    *,
    supervisor_unit: str,
    labels: Sequence[str],
    launcher: SystemdSupervisorLauncher,
    runtime_directory: Path,
    workdir: Path,
    proc_root: Path,
    cgroup_root: Path,
    memory_max_bytes: int,
    register_unit: Callable[[str, str], None],
) -> tuple[list[WorkerProbe], dict[str, dict[str, float]]]:
    """Start workers through distinct authenticated RPC clients at one barrier."""
    normalized_labels = tuple(labels)
    if len(normalized_labels) < 2:
        raise ValueError("au moins deux clients RPC sont requis pour tester la concurrence")
    if any(not isinstance(label, str) or not label.strip() for label in normalized_labels):
        raise ValueError("les libellés worker doivent être des chaînes non vides")
    if len(set(normalized_labels)) != len(normalized_labels):
        raise ValueError("les libellés worker concurrents doivent être uniques")

    start_barrier = threading.Barrier(len(normalized_labels))
    timing_lock = threading.Lock()
    timings: dict[str, dict[str, float]] = {}

    def spawn_one(label: str) -> WorkerProbe:
        try:
            # Each caller gets a separately authenticated RPC client. The barrier
            # is reached only after all clients have connected to the same daemon.
            client = launcher.connect(generation_id, runtime_dir=runtime_directory)
            if client.generation_id != generation_id or client.unit_name != supervisor_unit:
                raise RuntimeError("un client RPC concurrent est connecté à un autre daemon")
            start_barrier.wait(timeout=30.0)
            request_started = time.monotonic()
            worker = spawn_worker(
                client,
                label=label,
                launcher=launcher,
                workdir=workdir,
                proc_root=proc_root,
                cgroup_root=cgroup_root,
                memory_max_bytes=memory_max_bytes,
                register_unit=register_unit,
            )
            response_received = time.monotonic()
            with timing_lock:
                timings[label] = {
                    "request_started_at": request_started,
                    "response_received_at": response_received,
                }
            return worker
        except BaseException:
            start_barrier.abort()
            raise

    with ThreadPoolExecutor(
        max_workers=len(normalized_labels),
        thread_name_prefix="sensoriq-rpc-spawn",
    ) as executor:
        futures = [executor.submit(spawn_one, label) for label in normalized_labels]
        workers = [future.result(timeout=60.0) for future in futures]

    return workers, timings


def require_worker_alive(
    worker: WorkerProbe,
    *,
    systemctl: str,
    proc_root: Path,
    cgroup_root: Path,
) -> dict[str, object]:
    """Require the original PID, unit and cgroup to remain active."""
    if runtime_probe._process_start_time(proc_root, worker.pid) != worker.start_time_ticks:
        raise RuntimeError(f"le worker survivant {worker.worker_uuid} a disparu ou changé de PID")
    state = runtime_probe._unit_state(systemctl, worker.unit_name)
    if (
        state.active_state != "active"
        or state.sub_state not in {"running", "start"}
        or state.main_pid != worker.pid
        or state.control_group != worker.control_group
    ):
        raise RuntimeError(f"l'unité du worker survivant {worker.worker_uuid} n'est plus active")
    count = runtime_probe._count_cgroup_processes(
        runtime_probe._cgroup_directory(cgroup_root, worker.control_group)
    )
    if count is None or count < 1:
        raise RuntimeError(f"cgroup du worker survivant {worker.worker_uuid} vide ou indéterminé")
    return {
        "pid": worker.pid,
        "unit_name": worker.unit_name,
        "control_group": worker.control_group,
        "active_state": state.active_state,
        "sub_state": state.sub_state,
        "process_count": count,
    }


def unit_is_unloaded_and_cgroup_absent(
    *,
    systemctl: str,
    unit_name: str,
    control_group: str,
    cgroup_root: Path,
) -> bool:
    """Confirm LoadState=not-found and absence of the unit's cgroup directory."""
    cgroup_directory = runtime_probe._cgroup_directory(cgroup_root, control_group)
    try:
        cgroup_directory.lstat()
    except FileNotFoundError:
        pass
    except OSError:
        return False
    else:
        return False

    result = runtime_probe._run(
        [
            systemctl,
            "--user",
            "show",
            unit_name,
            "--no-pager",
            "--property=LoadState",
        ],
        timeout=8.0,
    )
    if result.returncode != 0 or result.stdout.strip() != "LoadState=not-found":
        return False

    # Recheck after querying systemd to close the observation race.
    try:
        cgroup_directory.lstat()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return False


def wait_unit_terminated(
    *,
    systemctl: str,
    unit_name: str,
    expected_control_group: str,
    cgroup_root: Path,
    timeout: float,
) -> runtime_probe.UnitState:
    """Wait through systemd's unload-before-cgroup-removal race."""
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while True:
        try:
            state = runtime_probe._unit_state(systemctl, unit_name)
        except Exception as error:
            last_error = error
            if unit_is_unloaded_and_cgroup_absent(
                systemctl=systemctl,
                unit_name=unit_name,
                control_group=expected_control_group,
                cgroup_root=cgroup_root,
            ):
                return runtime_probe.UnitState(
                    active_state="inactive",
                    sub_state="dead",
                    main_pid=0,
                    control_group="",
                    result=None,
                    exec_main_code=None,
                    exec_main_status=None,
                )
        else:
            if state.load_state == "not-found":
                if unit_is_unloaded_and_cgroup_absent(
                    systemctl=systemctl,
                    unit_name=unit_name,
                    control_group=expected_control_group,
                    cgroup_root=cgroup_root,
                ):
                    return state
            elif state.active_state in {"inactive", "failed"} and state.main_pid == 0:
                control_group = state.control_group or expected_control_group
                process_count = runtime_probe._count_cgroup_processes(
                    runtime_probe._cgroup_directory(cgroup_root, control_group)
                )
                if process_count == 0:
                    return state

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            message = (
                f"unité {unit_name} non terminée ou cgroup toujours présent après {timeout:.1f}s"
            )
            if last_error is not None:
                raise TimeoutError(f"{message}: {last_error}") from last_error
            raise TimeoutError(message)
        time.sleep(min(0.1, remaining))


def stop_unit_and_wait(
    *,
    systemctl: str,
    unit_name: str,
    expected_control_group: str,
    cgroup_root: Path,
    stop_timeout: float,
    wait_timeout: float,
) -> None:
    """Stop a loaded unit; an already-unloaded unit is accepted only with no cgroup."""
    if unit_is_unloaded_and_cgroup_absent(
        systemctl=systemctl,
        unit_name=unit_name,
        control_group=expected_control_group,
        cgroup_root=cgroup_root,
    ):
        return

    stopped = runtime_probe._run(
        [systemctl, "--user", "stop", unit_name],
        timeout=stop_timeout,
    )
    if stopped.returncode != 0 and not unit_is_unloaded_and_cgroup_absent(
        systemctl=systemctl,
        unit_name=unit_name,
        control_group=expected_control_group,
        cgroup_root=cgroup_root,
    ):
        raise RuntimeError(stopped.stderr.strip() or "systemctl stop refusé")

    wait_unit_terminated(
        systemctl=systemctl,
        unit_name=unit_name,
        expected_control_group=expected_control_group,
        cgroup_root=cgroup_root,
        timeout=wait_timeout,
    )
