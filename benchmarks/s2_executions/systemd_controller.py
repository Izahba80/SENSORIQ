"""Fail-closed controller for transient systemd worker services.

This controller is deliberately not wired into Supervisor.spawn(). It starts
one uniquely named worker service, verifies systemd and cgroup state, then
requires authenticated readiness before returning a lifecycle handle.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from benchmarks.s2_executions.readiness_systemd import authenticate_systemd_readiness
from benchmarks.s2_executions.readiness_transport import ReadinessFrame
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_lifecycle import (
    SystemdCommandError,
    SystemdCommandRunner,
    SystemdServiceWorkerLifecycle,
    count_cgroup_processes,
)
from benchmarks.s2_executions.systemd_properties import (
    SystemdPropertyError,
    parse_unit_properties,
    validate_worker_properties,
)


class ReadinessReceiver(Protocol):
    """Bounded single-frame channel; production must use UnixReadinessServer."""

    def receive(self, *, timeout: float | None = None) -> ReadinessFrame: ...


class SystemdWorkerController:
    """Create and validate one transient systemd worker service."""

    _WORKER_PROPERTIES = (
        "MainPID",
        "ActiveState",
        "SubState",
        "ControlGroup",
        "Type",
        "WorkingDirectory",
        "StandardOutput",
        "StandardError",
        "KillMode",
        "MemoryMax",
        "MemorySwapMax",
        "BindsTo",
        "After",
        "Result",
        "ExecMainCode",
        "ExecMainStatus",
    )

    def __init__(
        self,
        *,
        runner: SystemdCommandRunner | None = None,
        systemd_run: str = "systemd-run",
        systemctl: str = "systemctl",
        cgroup_root: Path = Path("/sys/fs/cgroup"),
        proc_root: Path = Path("/proc"),
        command_timeout: float = 5.0,
        startup_timeout: float = 15.0,
        cleanup_timeout: float = 10.0,
        poll_interval: float = 0.05,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if min(command_timeout, startup_timeout, cleanup_timeout, poll_interval) <= 0:
            raise ValueError("les délais doivent être strictement positifs")
        self.runner = runner
        self.systemd_run = systemd_run
        self.systemctl = systemctl
        self.cgroup_root = cgroup_root
        self.proc_root = proc_root
        self.command_timeout = command_timeout
        self.startup_timeout = startup_timeout
        self.cleanup_timeout = cleanup_timeout
        self.poll_interval = poll_interval
        self._monotonic = monotonic
        self._sleep = sleep

    @staticmethod
    def _validate_unit_name(unit_name: str) -> None:
        if (
            not unit_name.endswith(".service")
            or unit_name.startswith("-")
            or re.fullmatch(r"[A-Za-z0-9_.:@-]+\.service", unit_name) is None
        ):
            raise ValueError("nom d'unité .service invalide")

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command_timeout = self.command_timeout
        if timeout is not None:
            if timeout <= 0:
                raise subprocess.TimeoutExpired(list(args), timeout)
            command_timeout = min(command_timeout, timeout)
        if self.runner is None:
            result = subprocess.run(  # noqa: S603
                list(args),
                capture_output=True,
                text=True,
                check=False,
                timeout=command_timeout,
            )
        else:
            result = self.runner.run(args, timeout=command_timeout)
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "erreur systemd"
            raise SystemdCommandError(f"{' '.join(args)}: {detail}")
        return result

    def _show(
        self,
        unit_name: str,
        property_names: Sequence[str],
        *,
        timeout: float | None = None,
    ) -> dict[str, str]:
        args = [
            self.systemctl,
            "--user",
            "show",
            unit_name,
            "--no-pager",
            *(f"--property={name}" for name in property_names),
        ]
        output = self._run(args, timeout=timeout).stdout
        values: dict[str, str] = {}
        for line_number, line in enumerate(output.splitlines(), start=1):
            if not line:
                continue
            name, separator, value = line.partition("=")
            if not separator or not name or name in values:
                raise SystemdCommandError(
                    f"sortie systemctl invalide pour {unit_name}, ligne {line_number}"
                )
            values[name] = value.strip()
        missing = sorted(set(property_names) - values.keys())
        if missing:
            raise SystemdCommandError(
                f"propriétés systemctl absentes pour {unit_name}: {', '.join(missing)}"
            )
        return values

    @staticmethod
    def _validate_readiness_value(value: str, field: str, *, maximum: int) -> None:
        if (
            not isinstance(value, str)
            or not value
            or len(value) > maximum
            or any(ord(character) < 32 for character in value)
        ):
            raise ValueError(f"{field} readiness invalide")

    def _supervisor_cgroup(
        self,
        supervisor_unit: str,
        expected_identity: SupervisorIdentity,
    ) -> str:
        values = self._show(
            supervisor_unit,
            ("MainPID", "ActiveState", "SubState", "ControlGroup"),
        )
        if values["ActiveState"] != "active" or values["SubState"] not in {
            "running",
            "start",
        }:
            raise SystemdCommandError(
                f"unité superviseur non active: {values['ActiveState']}/{values['SubState']}"
            )
        try:
            main_pid = int(values["MainPID"], 10)
        except ValueError as error:
            raise SystemdCommandError("MainPID du superviseur invalide") from error
        if expected_identity.unit_name != supervisor_unit or expected_identity.main_pid != main_pid:
            raise SystemdCommandError("MainPID du superviseur différent de l'identité capturée")
        control_group = values["ControlGroup"]
        if (
            not control_group.startswith("/")
            or ".." in control_group.split("/")
            or control_group != expected_identity.control_group
        ):
            raise SystemdCommandError(
                "ControlGroup du superviseur différent de l'identité capturée"
            )
        return control_group

    def _worker_properties(
        self,
        unit_name: str,
        *,
        working_directory: Path,
        log_path: Path,
    ):
        output = self._show(unit_name, self._WORKER_PROPERTIES)
        # systemd exposes these D-Bus properties as output modes only.
        # The actual file target and append flag are checked against /proc/<pid>/fd.
        expected_properties = {
            "Type": "exec",
            "WorkingDirectory": str(working_directory),
            "StandardOutput": "append",
            "StandardError": "append",
        }
        for name, expected in expected_properties.items():
            if output[name] != expected:
                raise SystemdCommandError(
                    f"{name} de {unit_name} différent de la configuration demandée"
                )
        try:
            return parse_unit_properties(
                "\n".join(f"{name}={value}" for name, value in output.items())
            )
        except SystemdPropertyError as error:
            raise SystemdCommandError(f"propriétés invalides pour {unit_name}: {error}") from error

    def _verify_cgroup(
        self,
        *,
        main_pid: int,
        control_group: str,
        supervisor_cgroup: str,
        expected_memory_max_bytes: int,
    ) -> None:
        if control_group == supervisor_cgroup:
            raise SystemdCommandError("le cgroup worker doit être distinct du superviseur")

        cgroup_dir = self.cgroup_root / control_group.lstrip("/")
        memory_max_path = cgroup_dir / "memory.max"
        memory_swap_max_path = cgroup_dir / "memory.swap.max"
        processes_path = cgroup_dir / "cgroup.procs"
        try:
            memory_max = memory_max_path.read_text(encoding="ascii").strip()
            memory_swap_max = memory_swap_max_path.read_text(encoding="ascii").strip()
            process_ids = processes_path.read_text(encoding="ascii").splitlines()
        except OSError as error:
            raise SystemdCommandError(f"lecture du cgroup worker impossible: {error}") from error

        if memory_max != str(expected_memory_max_bytes):
            raise SystemdCommandError("memory.max ne correspond pas à la limite demandée")
        if memory_swap_max != "0":
            raise SystemdCommandError(
                "memory.swap.max doit être égal à zéro pour interdire le swap worker"
            )
        try:
            process_set = {int(value) for value in process_ids if value}
        except ValueError as error:
            raise SystemdCommandError("cgroup.procs contient un PID invalide") from error
        if main_pid not in process_set:
            raise SystemdCommandError("MainPID absent de cgroup.procs")

        try:
            proc_lines = (
                (self.proc_root / str(main_pid) / "cgroup").read_text(encoding="utf-8").splitlines()
            )
        except OSError as error:
            raise SystemdCommandError(f"lecture /proc/{main_pid}/cgroup impossible") from error
        actual_cgroup = next(
            (line.partition("::")[2] for line in proc_lines if line.startswith("0::")),
            None,
        )
        if actual_cgroup != control_group:
            raise SystemdCommandError("MainPID absent du ControlGroup déclaré par systemd")

    def _verify_worker_stdio(self, *, main_pid: int, log_path: Path) -> None:
        """Verify stdout/stderr target the private log file with O_APPEND."""
        try:
            expected = log_path.stat()
        except OSError as error:
            raise SystemdCommandError(
                f"fichier de journal du worker inaccessible: {log_path}"
            ) from error
        if not stat.S_ISREG(expected.st_mode):
            raise SystemdCommandError("le journal du worker doit être un fichier régulier")
        if os.name == "posix" and stat.S_IMODE(expected.st_mode) != 0o600:
            raise SystemdCommandError("le journal du worker doit rester privé (mode 0600)")

        proc_directory = self.proc_root / str(main_pid)
        for descriptor in (1, 2):
            descriptor_path = proc_directory / "fd" / str(descriptor)
            descriptor_info_path = proc_directory / "fdinfo" / str(descriptor)
            try:
                observed = descriptor_path.stat()
                descriptor_info = descriptor_info_path.read_text(encoding="ascii")
            except OSError as error:
                raise SystemdCommandError(
                    f"impossible de vérifier fd {descriptor} du worker {main_pid}"
                ) from error

            if not stat.S_ISREG(observed.st_mode):
                raise SystemdCommandError(
                    f"fd {descriptor} du worker ne pointe pas vers un fichier régulier"
                )
            if (observed.st_dev, observed.st_ino) != (expected.st_dev, expected.st_ino):
                raise SystemdCommandError(
                    f"fd {descriptor} du worker ne pointe pas vers le journal attendu"
                )

            flags_value = next(
                (
                    line.partition(":")[2].strip()
                    for line in descriptor_info.splitlines()
                    if line.partition(":")[0] == "flags"
                ),
                None,
            )
            if flags_value is None:
                raise SystemdCommandError(f"flags fdinfo absents pour fd {descriptor} du worker")
            try:
                descriptor_flags = int(flags_value, 8)
            except ValueError as error:
                raise SystemdCommandError(
                    f"flags fdinfo invalides pour fd {descriptor} du worker"
                ) from error
            # Linux /proc/<pid>/fdinfo reports open flags in octal; O_APPEND is 02000.
            if (descriptor_flags & 0o2000) == 0:
                raise SystemdCommandError(
                    f"fd {descriptor} du worker n'est pas ouvert en append"
                )

    def _wait_for_terminal(self, unit_name: str, *, deadline: float) -> None:
        while True:
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(f"expiration en attendant l'arrêt de {unit_name}")
            values = self._show(
                unit_name,
                ("ActiveState",),
                timeout=remaining,
            )
            active_state = values["ActiveState"]
            if active_state in {"inactive", "failed"}:
                return
            if active_state not in {"active", "activating", "deactivating"}:
                raise SystemdCommandError(
                    f"ActiveState inconnu pendant le nettoyage de {unit_name}: {active_state!r}"
                )
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(f"expiration en attendant l'arrêt de {unit_name}")
            self._sleep(min(self.poll_interval, remaining))

    def _verify_cgroup_empty(self, control_group: str) -> None:
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise SystemdCommandError("ControlGroup invalide pendant le nettoyage")
        cgroup_dir = self.cgroup_root / control_group.lstrip("/")
        active = count_cgroup_processes(cgroup_dir)
        if active is not None and active > 0:
            raise SystemdCommandError(
                f"cgroup {control_group} contient encore {active} processus après l'arrêt"
            )

    def _cleanup_failed_start(
        self,
        unit_name: str,
        *,
        expected_control_group: str | None = None,
    ) -> None:
        deadline = self._monotonic() + self.cleanup_timeout

        # systemd-run peut expirer côté client après avoir soumis le démarrage.
        # LoadState=not-found immédiat ne prouve donc pas que l'unité ne sera pas créée.
        while True:
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(
                    f"expiration en attendant l'apparition de l'unité {unit_name}"
                )
            values = self._show(
                unit_name,
                ("LoadState", "ActiveState", "ControlGroup"),
                timeout=remaining,
            )
            load_state = values["LoadState"]
            if load_state == "loaded":
                break
            if load_state != "not-found":
                raise SystemdCommandError(f"LoadState inattendu pour {unit_name}: {load_state!r}")
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(
                    f"expiration en attendant l'apparition de l'unité {unit_name}"
                )
            self._sleep(min(self.poll_interval, remaining))

        control_group = values["ControlGroup"]
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise SystemdCommandError(
                f"ControlGroup indisponible ou invalide avant nettoyage de {unit_name}"
            )
        control_groups = {control_group}
        if expected_control_group and (
            not expected_control_group.startswith("/") or ".." in expected_control_group.split("/")
        ):
            raise SystemdCommandError("ControlGroup observé au démarrage invalide")
        if expected_control_group:
            control_groups.add(expected_control_group)

        remaining = deadline - self._monotonic()
        if remaining <= 0:
            raise SystemdCommandError(f"expiration avant l'arrêt de {unit_name}")
        try:
            self._run(
                [self.systemctl, "--user", "stop", unit_name],
                timeout=remaining,
            )
        except SystemdCommandError:
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(f"expiration pendant l'arrêt de {unit_name}") from None
            terminal = self._show(
                unit_name,
                ("LoadState", "ActiveState"),
                timeout=remaining,
            )
            unit_is_terminal = terminal["LoadState"] == "loaded" and (
                terminal["ActiveState"] in {"inactive", "failed"}
            )
            if unit_is_terminal:
                for path in control_groups:
                    self._verify_cgroup_empty(path)
                return
            raise

        self._wait_for_terminal(unit_name, deadline=deadline)
        for path in control_groups:
            self._verify_cgroup_empty(path)

    def start_worker(
        self,
        *,
        unit_name: str,
        supervisor_unit: str,
        supervisor_identity: SupervisorIdentity,
        command: Sequence[str],
        working_directory: Path,
        log_path: Path,
        memory_max_bytes: int,
        readiness_server: ReadinessReceiver,
        generation_id: str,
        worker_uuid: str,
        expected_instance_id: str,
        expected_token: str,
    ) -> SystemdServiceWorkerLifecycle:
        """Start a worker and return a handle only after authenticated readiness."""
        self._validate_unit_name(unit_name)
        self._validate_unit_name(supervisor_unit)
        try:
            canonical_supervisor_unit = supervisor_unit_name(generation_id)
            canonical_worker_unit = worker_unit_name(generation_id, worker_uuid)
        except ValueError as error:
            raise ValueError(f"identité de génération/worker invalide: {error}") from error
        if supervisor_unit != canonical_supervisor_unit:
            raise ValueError("l'unité superviseur ne correspond pas à generation_id")
        if unit_name != canonical_worker_unit:
            raise ValueError("l'unité worker ne correspond pas à generation_id et worker_uuid")
        if unit_name == supervisor_unit:
            raise ValueError("l'unité worker et l'unité superviseur doivent être distinctes")
        if (
            not isinstance(supervisor_identity, SupervisorIdentity)
            or supervisor_identity.generation_id != generation_id
            or supervisor_identity.unit_name != supervisor_unit
        ):
            raise ValueError("identité propriétaire du superviseur incohérente")
        if not working_directory.is_absolute():
            raise ValueError("working_directory doit être absolu")
        if not log_path.is_absolute():
            raise ValueError("log_path doit être absolu")
        if "\\x00" in str(working_directory) or "\\x00" in str(log_path):
            raise ValueError("chemin worker invalide")
        if memory_max_bytes <= 0:
            raise ValueError("memory_max_bytes doit être strictement positif")
        if not command or any(not part or "\x00" in part for part in command):
            raise ValueError("command doit contenir des arguments non vides et sans NUL")
        self._validate_readiness_value(expected_instance_id, "instance_id", maximum=256)
        self._validate_readiness_value(expected_token, "token", maximum=512)

        supervisor_cgroup = self._supervisor_cgroup(supervisor_unit, supervisor_identity)
        args = [
            self.systemd_run,
            "--user",
            "--quiet",
            "--no-block",
            f"--unit={unit_name}",
            "--property=Type=exec",
            "--property=Restart=no",
            "--property=KillMode=control-group",
            # systemd 255.4 rejects JobTimeoutSec on transient units: its
            # JobTimeoutUSec setter falls through to the unsupported-property
            # path. Startup remains bounded by JobRunningTimeoutSec and
            # TimeoutStartSec; cleanup is bounded by this controller.
            f"--property=JobRunningTimeoutSec={self.startup_timeout}s",
            f"--property=TimeoutStartSec={self.startup_timeout}s",
            f"--property=MemoryMax={memory_max_bytes}",
            "--property=MemorySwapMax=0",
            f"--property=WorkingDirectory={working_directory}",
            f"--property=StandardOutput=append:{log_path}",
            f"--property=StandardError=append:{log_path}",
            f"--property=BindsTo={supervisor_unit}",
            f"--property=After={supervisor_unit}",
            "--",
            *command,
        ]
        try:
            self._run(args)
        except subprocess.TimeoutExpired as error:
            # systemd-run may have submitted the unit before its client timed out.
            try:
                self._cleanup_failed_start(unit_name)
            except Exception as cleanup_error:
                raise SystemdCommandError(
                    f"expiration de systemd-run pour {unit_name}; "
                    f"échec du nettoyage: {cleanup_error}"
                ) from error
            raise SystemdCommandError(
                f"expiration de systemd-run pour {unit_name}; "
                "arrêt et nettoyage de l'unité vérifiés"
            ) from error

        observed_control_group: str | None = None
        try:
            deadline = self._monotonic() + self.startup_timeout
            while True:
                properties = self._worker_properties(
                    unit_name,
                    working_directory=working_directory,
                    log_path=log_path,
                )
                if properties.control_group:
                    observed_control_group = properties.control_group
                if properties.active_state == "active" and properties.sub_state in {
                    "running",
                    "start",
                }:
                    validate_worker_properties(
                        properties,
                        expected_supervisor_unit=supervisor_unit,
                        expected_memory_max_bytes=memory_max_bytes,
                    )
                    self._verify_cgroup(
                        main_pid=properties.main_pid,
                        control_group=properties.control_group,
                        supervisor_cgroup=supervisor_cgroup,
                        expected_memory_max_bytes=memory_max_bytes,
                    )
                    worker_lifecycle = SystemdServiceWorkerLifecycle(
                        unit_name,
                        properties.control_group,
                        expected_supervisor_unit=supervisor_unit,
                        expected_memory_max_bytes=memory_max_bytes,
                        runner=self.runner,
                        cgroup_root=self.cgroup_root,
                        proc_root=self.proc_root,
                        command_timeout=self.command_timeout,
                        poll_interval=self.poll_interval,
                        monotonic=self._monotonic,
                        sleep=self._sleep,
                    )
                    remaining = deadline - self._monotonic()
                    if remaining <= 0:
                        raise SystemdCommandError(
                            f"expiration readiness au démarrage du worker {unit_name}"
                        )
                    frame = readiness_server.receive(timeout=remaining)
                    message = authenticate_systemd_readiness(
                        frame,
                        expected_generation_id=generation_id,
                        expected_worker_uuid=worker_uuid,
                        expected_instance_id=expected_instance_id,
                        expected_token=expected_token,
                        expected_worker_unit=unit_name,
                        lifecycle=worker_lifecycle,
                    )
                    self._verify_worker_stdio(
                        main_pid=message.worker_pid,
                        log_path=log_path,
                    )
                    if self._monotonic() >= deadline:
                        raise SystemdCommandError(
                            f"expiration après authentification readiness du worker {unit_name}"
                        )
                    # Revalidate just before publishing the handle to narrow the
                    # process-exit race after the peer-authentication checks.
                    if (
                        not worker_lifecycle.alive()
                        or worker_lifecycle.pid != message.worker_pid
                        or not worker_lifecycle.contains(message.worker_pid)
                    ):
                        raise SystemdCommandError(
                            "identité worker modifiée après authentification readiness"
                        )
                    # Recheck owner-unit identity after the readiness handshake,
                    # immediately before publishing the worker lifecycle handle.
                    self._supervisor_cgroup(supervisor_unit, supervisor_identity)
                    return worker_lifecycle
                if properties.active_state in {"inactive", "failed"}:
                    raise SystemdCommandError(
                        f"worker {unit_name} n'a pas démarré: "
                        f"{properties.active_state}/{properties.sub_state}, "
                        f"Result={properties.result}, ExecMainCode={properties.exec_main_code}, "
                        f"ExecMainStatus={properties.exec_main_status}"
                    )
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    raise SystemdCommandError(f"expiration au démarrage du worker {unit_name}")
                self._sleep(min(self.poll_interval, remaining))
        except Exception as error:
            try:
                self._cleanup_failed_start(unit_name, expected_control_group=observed_control_group)
            except Exception as cleanup_error:
                raise SystemdCommandError(
                    f"échec du démarrage de {unit_name}: {error}; "
                    f"échec du nettoyage: {cleanup_error}"
                ) from error
            if isinstance(error, SystemdCommandError):
                raise
            raise SystemdCommandError(f"échec du démarrage de {unit_name}: {error}") from error
