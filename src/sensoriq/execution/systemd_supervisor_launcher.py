"""Launch and stop one generation-owned Supervisor daemon through systemd-run."""

from __future__ import annotations

import math
import os
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Protocol

from sensoriq.execution.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    inspect_supervisor_identity,
    new_generation_id,
    supervisor_unit_name,
)
from sensoriq.execution.supervisor_ipc import (
    SupervisorIpcError,
    UnixSupervisorRpcClient,
)
from sensoriq.execution.supervisor_rpc import (
    JsonValue,
    SupervisorRpcResponse,
)
from sensoriq.execution.systemd_lifecycle import (
    SubprocessSystemdRunner,
    SystemdCommandError,
    SystemdCommandRunner,
    count_cgroup_processes,
)


class SupervisorRpcClient(Protocol):
    """Minimal client surface required by the generation launcher."""

    def call(
        self,
        operation: str,
        arguments: dict[str, JsonValue] | None = None,
        *,
        request_id: str | None = None,
    ) -> SupervisorRpcResponse: ...


IdentityInspector = Callable[[str], SupervisorIdentity]
ClientFactory = Callable[[Path, SupervisorIdentity, float], SupervisorRpcClient]


def _positive_timeout(value: object, field: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{field} doit être fini et strictement positif")
    return float(value)


def _parse_properties(output: str, required: set[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, line in enumerate(output.splitlines(), start=1):
        if not line:
            continue
        name, separator, value = line.partition("=")
        if not separator or not name or name in values:
            raise SystemdCommandError(f"sortie systemctl invalide à la ligne {line_number}")
        values[name] = value.strip()
    missing = sorted(required - values.keys())
    if missing:
        raise SystemdCommandError("propriétés systemctl absentes : " + ", ".join(missing))
    return values


def _validate_runtime_directory(path: Path) -> None:
    try:
        info = path.lstat()
    except OSError as error:
        raise SystemdCommandError(f"XDG_RUNTIME_DIR absent ou inaccessible : {path}") from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SystemdCommandError("XDG_RUNTIME_DIR doit être un répertoire réel")
    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is None or info.st_uid != get_effective_uid():
        raise SystemdCommandError("XDG_RUNTIME_DIR n'appartient pas à l'UID effectif")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise SystemdCommandError("XDG_RUNTIME_DIR doit être privé (permissions 0700)")


class SystemdSupervisorHandle:
    """Remote handle for one daemon generation; no local Supervisor object is exposed."""

    def __init__(
        self,
        launcher: SystemdSupervisorLauncher,
        generation_id: str,
        unit_name: str,
        identity: SupervisorIdentity,
        client: SupervisorRpcClient,
    ) -> None:
        self.generation_id = generation_id
        self.unit_name = unit_name
        self.identity = identity
        self._launcher = launcher
        self._client = client
        self._stopped = False

    def call(
        self,
        operation: str,
        arguments: dict[str, JsonValue] | None = None,
        *,
        request_id: str | None = None,
    ) -> SupervisorRpcResponse:
        if self._stopped:
            raise SystemdCommandError("le daemon Supervisor est déjà arrêté")
        return self._client.call(
            operation,
            arguments,
            request_id=request_id,
        )

    def stop(self) -> None:
        """Request graceful shutdown, then verify systemd and cgroup termination."""
        self._launcher.stop(self)


class SystemdSupervisorLauncher:
    """Create a private systemd service and wait for its authenticated RPC endpoint.

    The daemon runs in the foreground as the service MainPID. Worker creation
    uses Popen by default; the per-worker systemd backend is an explicit opt-in
    requiring a positive MemoryMax value in bytes.
    """

    _STOP_PROPERTIES: ClassVar[set[str]] = {
        "LoadState",
        "ActiveState",
        "SubState",
        "MainPID",
        "ControlGroup",
    }

    def __init__(
        self,
        *,
        runner: SystemdCommandRunner | None = None,
        systemd_run: str = "systemd-run",
        systemctl: str = "systemctl",
        python_executable: str | Path | None = None,
        working_directory: str | Path | None = None,
        cgroup_root: str | Path = "/sys/fs/cgroup",
        proc_root: str | Path = "/proc",
        command_timeout_s: float = 5.0,
        startup_timeout_s: float = 20.0,
        shutdown_timeout_s: float = 10.0,
        poll_interval_s: float = 0.1,
        identity_inspector: IdentityInspector | None = None,
        client_factory: ClientFactory | None = None,
        generation_id_factory: Callable[[], str] = new_generation_id,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        retain_exit_metadata: bool = False,
    ) -> None:
        self.command_timeout_s = _positive_timeout(
            command_timeout_s,
            "command_timeout_s",
        )
        self.startup_timeout_s = _positive_timeout(
            startup_timeout_s,
            "startup_timeout_s",
        )
        self.shutdown_timeout_s = _positive_timeout(
            shutdown_timeout_s,
            "shutdown_timeout_s",
        )
        self.poll_interval_s = _positive_timeout(
            poll_interval_s,
            "poll_interval_s",
        )
        if type(retain_exit_metadata) is not bool:
            raise ValueError("retain_exit_metadata doit être booléen")
        self.retain_exit_metadata = retain_exit_metadata
        self.runner = runner or SubprocessSystemdRunner()
        self.systemd_run = systemd_run
        self.systemctl = systemctl
        python_path = Path(python_executable or sys.executable).expanduser()
        # Keep the virtual-environment entry point: resolving it follows the
        # .venv/bin/python symlink and bypasses pyvenv.cfg at runtime.
        self.python_executable = os.path.abspath(os.fspath(python_path))
        default_working_directory = Path(__file__).resolve().parents[2]
        self.working_directory = (
            Path(working_directory or default_working_directory).expanduser().resolve()
        )
        self.cgroup_root = Path(cgroup_root)
        self.proc_root = Path(proc_root)
        self._monotonic = monotonic
        self._sleep = sleep
        self._identity_inspector = identity_inspector or self._inspect_identity
        self._client_factory = client_factory or self._create_client
        self._generation_id_factory = generation_id_factory

    def _inspect_identity(self, generation_id: str) -> SupervisorIdentity:
        return inspect_supervisor_identity(
            generation_id,
            runner=self.runner,
            systemctl=self.systemctl,
            proc_root=self.proc_root,
            command_timeout_s=self.command_timeout_s,
        )

    def _create_client(
        self,
        socket_path: Path,
        identity: SupervisorIdentity,
        timeout: float,
    ) -> SupervisorRpcClient:
        return UnixSupervisorRpcClient(
            socket_path,
            supervisor_identity=identity,
            timeout=timeout,
        )

    def _run(
        self,
        arguments: Sequence[str],
        *,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command_timeout = self.command_timeout_s
        if timeout is not None:
            command_timeout = min(
                command_timeout,
                _positive_timeout(timeout, "timeout"),
            )
        try:
            result = self.runner.run(arguments, timeout=command_timeout)
        except (OSError, subprocess.SubprocessError) as error:
            raise SystemdCommandError(f"commande systemd impossible ({arguments[0]})") from error
        return result

    @staticmethod
    def _validate_daemon_identity(
        identity: SupervisorIdentity,
        generation_id: str,
    ) -> None:
        expected_unit = supervisor_unit_name(generation_id)
        if identity.generation_id != generation_id or identity.unit_name != expected_unit:
            raise SystemdCommandError("l'identité découverte appartient à une autre génération")

    def _build_start_arguments(
        self,
        *,
        unit_name: str,
        generation_id: str,
        database: Path,
        workdir: Path,
        runtime_dir: Path,
        sample_ms: int,
        mem_limit_mb: int | None,
        watch_deaths: bool,
        synchronous: str,
        memory_budget_bytes: int | None,
        memory_max_heavy: int,
        worker_backend_mode: str,
        systemd_worker_memory_max_bytes: int | None,
    ) -> list[str]:
        arguments = [
            self.systemd_run,
            "--user",
            "--quiet",
            f"--unit={unit_name}",
            "--property=Type=exec",
            "--property=Restart=no",
            "--property=KillMode=control-group",
            f"--property=TimeoutStartSec={self.startup_timeout_s:g}s",
            f"--property=TimeoutStopSec={self.shutdown_timeout_s:g}s",
            f"--property=WorkingDirectory={self.working_directory}",
            "--",
            self.python_executable,
            "-m",
            "sensoriq.execution.supervisor_daemon",
            "--generation-id",
            generation_id,
            "--db",
            str(database),
            "--workdir",
            str(workdir),
            "--runtime-dir",
            str(runtime_dir),
            "--sample-ms",
            str(sample_ms),
            "--synchronous",
            synchronous,
            "--memory-max-heavy",
            str(memory_max_heavy),
            "--rpc-timeout",
            str(self.command_timeout_s),
        ]
        if mem_limit_mb is not None:
            arguments.extend(("--mem-limit-mb", str(mem_limit_mb)))
        if watch_deaths:
            arguments.append("--watch-deaths")
        if memory_budget_bytes is not None:
            arguments.extend(("--memory-budget-bytes", str(memory_budget_bytes)))
        if worker_backend_mode == "systemd":
            if systemd_worker_memory_max_bytes is None:
                raise ValueError("MemoryMax systemd doit être fourni explicitement")
            arguments.extend(("--worker-backend", "systemd"))
            arguments.extend(
                ("--systemd-worker-memory-max-bytes", str(systemd_worker_memory_max_bytes))
            )
        if self.retain_exit_metadata:
            arguments.insert(arguments.index("--"), "--remain-after-exit")
        return arguments

    @staticmethod
    def _validate_start_options(
        *,
        sample_ms: int,
        mem_limit_mb: int | None,
        memory_budget_bytes: int | None,
        memory_max_heavy: int,
    ) -> None:
        if type(sample_ms) is not int or sample_ms < 1:
            raise ValueError("sample_ms doit être un entier strictement positif")
        if mem_limit_mb is not None and (type(mem_limit_mb) is not int or mem_limit_mb < 1):
            raise ValueError("mem_limit_mb doit être un entier strictement positif")
        if memory_budget_bytes is not None and (
            type(memory_budget_bytes) is not int or memory_budget_bytes < 1
        ):
            raise ValueError("memory_budget_bytes doit être un entier strictement positif")
        if type(memory_max_heavy) is not int or memory_max_heavy < 0:
            raise ValueError("memory_max_heavy doit être un entier positif ou nul")

    def validate_start_options(
        self,
        *,
        runtime_dir: str | Path | None,
        sample_ms: int,
        mem_limit_mb: int | None,
        memory_budget_bytes: int | None,
        memory_max_heavy: int,
        worker_backend_mode: str,
        systemd_worker_memory_max_bytes: int | None,
    ) -> Path:
        """Validate start inputs and runtime permissions without starting systemd."""
        if not sys.platform.startswith("linux"):
            raise SystemdCommandError(
                "le launcher Supervisor systemd est disponible uniquement sous Linux"
            )
        self._validate_start_options(
            sample_ms=sample_ms,
            mem_limit_mb=mem_limit_mb,
            memory_budget_bytes=memory_budget_bytes,
            memory_max_heavy=memory_max_heavy,
        )
        if worker_backend_mode not in {"popen", "systemd"}:
            raise ValueError("worker_backend_mode doit être popen ou systemd")
        if worker_backend_mode == "systemd":
            if (
                type(systemd_worker_memory_max_bytes) is not int
                or systemd_worker_memory_max_bytes <= 0
            ):
                raise ValueError("systemd_worker_memory_max_bytes doit être strictement positif")
        elif systemd_worker_memory_max_bytes is not None:
            raise ValueError("systemd_worker_memory_max_bytes est réservé au backend systemd")
        runtime_value = (
            runtime_dir if runtime_dir is not None else os.environ.get("XDG_RUNTIME_DIR")
        )
        if runtime_value is None or not str(runtime_value):
            raise SystemdCommandError("XDG_RUNTIME_DIR doit désigner le répertoire runtime privé")
        runtime_root = Path(os.path.abspath(Path(runtime_value).expanduser()))
        _validate_runtime_directory(runtime_root)
        return runtime_root

    def connect(
        self,
        generation_id: str,
        *,
        runtime_dir: str | Path | None = None,
    ) -> SystemdSupervisorHandle:
        """Reconnect to an existing generation after authenticating its systemd owner."""
        if not sys.platform.startswith("linux"):
            raise SystemdCommandError(
                "la reconnexion au Supervisor systemd est disponible uniquement sous Linux"
            )
        unit_name = supervisor_unit_name(generation_id)
        runtime_value = (
            runtime_dir if runtime_dir is not None else os.environ.get("XDG_RUNTIME_DIR")
        )
        if runtime_value is None or not str(runtime_value):
            raise SystemdCommandError("XDG_RUNTIME_DIR doit désigner le répertoire runtime privé")
        runtime_root = Path(os.path.abspath(Path(runtime_value).expanduser()))
        _validate_runtime_directory(runtime_root)

        identity = self._identity_inspector(generation_id)
        self._validate_daemon_identity(identity, generation_id)
        socket_path = runtime_root / "sensoriq" / generation_id / "control.sock"
        client = self._client_factory(socket_path, identity, self.command_timeout_s)
        response = client.call("ping")
        if response.error is not None:
            raise SystemdCommandError(f"daemon Supervisor a refusé ping ({response.error.code})")
        if response.result != {"ok": True, "generation_id": generation_id}:
            raise SystemdCommandError("réponse ping du daemon Supervisor inattendue")
        return SystemdSupervisorHandle(self, generation_id, unit_name, identity, client)

    def stop_generation(
        self,
        generation_id: str,
        *,
        expected_control_group: str | None = None,
    ) -> None:
        """Stop one canonical generation unit and verify its cgroup is empty."""
        if not sys.platform.startswith("linux"):
            raise SystemdCommandError(
                "l'arrêt du Supervisor systemd est disponible uniquement sous Linux"
            )
        unit_name = supervisor_unit_name(generation_id)
        self._stop_unit_and_wait(
            unit_name,
            expected_control_group=expected_control_group,
        )

    def start(
        self,
        *,
        generation_id: str | None = None,
        db: str | Path,
        workdir: str | Path,
        runtime_dir: str | Path | None = None,
        sample_ms: int = 100,
        mem_limit_mb: int | None = None,
        watch_deaths: bool = False,
        synchronous: str = "NORMAL",
        memory_budget_bytes: int | None = None,
        memory_max_heavy: int = 2,
        worker_backend_mode: str = "popen",
        systemd_worker_memory_max_bytes: int | None = None,
    ) -> SystemdSupervisorHandle:
        """Start a daemon service and return only after its authenticated ping succeeds."""
        runtime_root = self.validate_start_options(
            runtime_dir=runtime_dir,
            sample_ms=sample_ms,
            mem_limit_mb=mem_limit_mb,
            memory_budget_bytes=memory_budget_bytes,
            memory_max_heavy=memory_max_heavy,
            worker_backend_mode=worker_backend_mode,
            systemd_worker_memory_max_bytes=systemd_worker_memory_max_bytes,
        )

        database = Path(db).expanduser().resolve()
        supervisor_workdir = Path(workdir).expanduser().resolve()
        generation_id = self._generation_id_factory() if generation_id is None else generation_id
        unit_name = supervisor_unit_name(generation_id)
        socket_path = runtime_root / "sensoriq" / generation_id / "control.sock"
        command = self._build_start_arguments(
            unit_name=unit_name,
            generation_id=generation_id,
            database=database,
            workdir=supervisor_workdir,
            runtime_dir=runtime_root,
            sample_ms=sample_ms,
            mem_limit_mb=mem_limit_mb,
            watch_deaths=watch_deaths,
            synchronous=synchronous,
            memory_budget_bytes=memory_budget_bytes,
            memory_max_heavy=memory_max_heavy,
            worker_backend_mode=worker_backend_mode,
            systemd_worker_memory_max_bytes=systemd_worker_memory_max_bytes,
        )

        try:
            start_result = self._run(command)
        except SystemdCommandError as start_error:
            try:
                self._stop_unit_and_wait(
                    unit_name,
                    expected_control_group=None,
                )
            except Exception as cleanup_error:
                raise SystemdCommandError(
                    "systemd-run a échoué ou expiré ; nettoyage de l'unité non confirmé"
                ) from cleanup_error
            raise SystemdCommandError(
                "systemd-run a échoué ; absence de processus daemon confirmée"
            ) from start_error

        if start_result.returncode != 0:
            try:
                self._stop_unit_and_wait(
                    unit_name,
                    expected_control_group=None,
                )
            except Exception as cleanup_error:
                raise SystemdCommandError(
                    "systemd-run n'a pas démarré ; nettoyage de l'unité non confirmé"
                ) from cleanup_error
            raise SystemdCommandError("systemd-run n'a pas démarré le daemon Supervisor")

        deadline = self._monotonic() + self.startup_timeout_s
        last_error: Exception | None = None
        last_identity: SupervisorIdentity | None = None
        while self._monotonic() < deadline:
            remaining = deadline - self._monotonic()
            try:
                identity = self._identity_inspector(generation_id)
                self._validate_daemon_identity(identity, generation_id)
                last_identity = identity
                client = self._client_factory(
                    socket_path,
                    identity,
                    max(0.001, min(self.command_timeout_s, remaining)),
                )
                response = client.call("ping")
                if response.error is not None:
                    raise SystemdCommandError(
                        f"daemon Supervisor a refusé ping ({response.error.code})"
                    )
                if response.result != {
                    "ok": True,
                    "generation_id": generation_id,
                }:
                    raise SystemdCommandError("réponse ping du daemon Supervisor inattendue")
                return SystemdSupervisorHandle(
                    self,
                    generation_id,
                    unit_name,
                    identity,
                    client,
                )
            except (SupervisorIdentityError, SupervisorIpcError) as error:
                last_error = error
                remaining = deadline - self._monotonic()
                if remaining > 0:
                    self._sleep(min(self.poll_interval_s, remaining))
            except Exception:
                try:
                    self._stop_unit_and_wait(
                        unit_name,
                        expected_control_group=(
                            last_identity.control_group if last_identity is not None else None
                        ),
                    )
                except Exception as cleanup_error:
                    raise SystemdCommandError(
                        "démarrage du daemon refusé et nettoyage de l'unité non confirmé"
                    ) from cleanup_error
                raise

        final_cleanup_error: Exception | None = None
        try:
            self._stop_unit_and_wait(
                unit_name,
                expected_control_group=(
                    last_identity.control_group if last_identity is not None else None
                ),
            )
        except Exception as error:
            final_cleanup_error = error
        message = "expiration de l'attente de readiness RPC du daemon Supervisor"
        if last_error is not None:
            message += f" ({type(last_error).__name__})"
        if final_cleanup_error is not None:
            raise SystemdCommandError(
                f"{message}; nettoyage de l'unité non confirmé"
            ) from final_cleanup_error
        raise SystemdCommandError(message) from last_error

    def _stop_unit_and_wait(
        self,
        unit_name: str,
        *,
        expected_control_group: str | None,
    ) -> None:
        stop_result = self._run(
            [self.systemctl, "--user", "stop", unit_name],
            timeout=self.command_timeout_s,
        )

        deadline = self._monotonic() + self.shutdown_timeout_s
        while self._monotonic() < deadline:
            remaining = deadline - self._monotonic()
            result = self._run(
                [
                    self.systemctl,
                    "--user",
                    "show",
                    unit_name,
                    "--no-pager",
                    "--property=LoadState",
                    "--property=ActiveState",
                    "--property=SubState",
                    "--property=MainPID",
                    "--property=ControlGroup",
                ],
                timeout=max(0.001, min(self.command_timeout_s, remaining)),
            )
            if result.returncode == 0:
                values = _parse_properties(result.stdout, self._STOP_PROPERTIES)
                load_state = values["LoadState"]
                if load_state not in {"loaded", "not-found"}:
                    raise SystemdCommandError(
                        f"LoadState inattendu pendant le nettoyage : {load_state!r}"
                    )
                if stop_result.returncode != 0 and load_state != "not-found":
                    raise SystemdCommandError(
                        "systemctl stop n'a pas confirmé l'arrêt du daemon"
                    )

                active_state = values["ActiveState"]
                sub_state = values["SubState"]
                try:
                    main_pid = int(values["MainPID"], 10)
                except ValueError as error:
                    raise SystemdCommandError("MainPID invalide pendant le nettoyage") from error

                if load_state == "not-found" and (
                    active_state != "inactive" or sub_state != "dead" or main_pid != 0
                ):
                    raise SystemdCommandError(
                        "état systemd incohérent pour une unité annoncée absente"
                    )

                control_group = values["ControlGroup"] or expected_control_group or ""
                if active_state in {"inactive", "failed"} and main_pid == 0:
                    if not control_group:
                        return
                    if not control_group.startswith("/") or ".." in control_group.split("/"):
                        raise SystemdCommandError("ControlGroup invalide pendant le nettoyage")
                    count = count_cgroup_processes(self.cgroup_root / control_group.lstrip("/"))
                    if count is None or count == 0:
                        return
            remaining = deadline - self._monotonic()
            if remaining > 0:
                self._sleep(min(self.poll_interval_s, remaining))
        raise SystemdCommandError(
            "expiration en attendant l'unité Supervisor inactive et son cgroup vide"
        )

    def stop(self, handle: SystemdSupervisorHandle) -> None:
        """Request RPC shutdown, then stop and verify the systemd service."""
        if handle._stopped:
            return
        rpc_error: Exception | None = None
        try:
            response = handle._client.call("shutdown")
            if response.error is not None:
                rpc_error = SystemdCommandError(
                    f"daemon Supervisor a refusé shutdown ({response.error.code})"
                )
            elif response.result != {
                "accepted": True,
                "generation_id": handle.generation_id,
            }:
                rpc_error = SystemdCommandError("réponse shutdown du daemon Supervisor inattendue")
        except Exception as error:
            rpc_error = error

        self._stop_unit_and_wait(
            handle.unit_name,
            expected_control_group=handle.identity.control_group,
        )
        handle._stopped = True
        if rpc_error is not None:
            raise SystemdCommandError(
                "arrêt systemd confirmé, mais l'échange RPC shutdown a échoué"
            ) from rpc_error
