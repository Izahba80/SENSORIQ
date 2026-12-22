"""Fail-closed controller for transient systemd worker services.

This controller is deliberately not wired into Supervisor.spawn(). It starts
one uniquely named worker service, verifies systemd and cgroup state, then
requires authenticated readiness before returning a lifecycle handle.
"""

from __future__ import annotations

import re
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from benchmarks.s2_executions.readiness_systemd import authenticate_systemd_readiness
from benchmarks.s2_executions.readiness_transport import ReadinessFrame
from benchmarks.s2_executions.systemd_lifecycle import (
    SystemdCommandError,
    SystemdCommandRunner,
    SystemdServiceWorkerLifecycle,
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
                raise SystemdCommandError("délai de commande épuisé")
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

    def _supervisor_cgroup(self, supervisor_unit: str) -> str:
        values = self._show(
            supervisor_unit,
            ("ActiveState", "SubState", "ControlGroup"),
        )
        if values["ActiveState"] != "active" or values["SubState"] not in {
            "running",
            "start",
        }:
            raise SystemdCommandError(
                f"unité superviseur non active: {values['ActiveState']}/{values['SubState']}"
            )
        control_group = values["ControlGroup"]
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise SystemdCommandError("ControlGroup du superviseur invalide")
        return control_group

    def _worker_properties(self, unit_name: str):
        output = self._show(unit_name, self._WORKER_PROPERTIES)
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

    def _wait_for_terminal(self, unit_name: str, *, deadline: float) -> None:
        while True:
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(f"expiration en attendant l'arrêt de {unit_name}")
            values = self._show(unit_name, ("ActiveState",), timeout=remaining)
            if values["ActiveState"] in {"inactive", "failed"}:
                return
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(f"expiration en attendant l'arrêt de {unit_name}")
            self._sleep(min(self.poll_interval, remaining))

    def _verify_cgroup_empty(self, control_group: str) -> None:
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise SystemdCommandError("ControlGroup invalide pendant le nettoyage")
        cgroup_dir = self.cgroup_root / control_group.lstrip("/")
        events_path = cgroup_dir / "cgroup.events"
        try:
            events = events_path.read_text(encoding="ascii").splitlines()
        except FileNotFoundError:
            # Un cgroup absent ne peut plus contenir de processus.
            if not cgroup_dir.exists():
                return
            raise SystemdCommandError(f"cgroup.events absent: {events_path}") from None
        except OSError as error:
            raise SystemdCommandError(
                f"lecture de cgroup.events impossible: {events_path}: {error}"
            ) from error

        values: dict[str, str] = {}
        for line in events:
            name, separator, value = line.partition(" ")
            if not separator or name in values or not value.strip():
                raise SystemdCommandError(f"cgroup.events invalide: {events_path}")
            values[name] = value.strip()
        if values.get("populated") != "0":
            raise SystemdCommandError(f"cgroup worker encore peuplé après arrêt: {control_group}")

    def _cleanup_failed_start(
        self,
        unit_name: str,
        *,
        expected_control_group: str | None = None,
    ) -> None:
        deadline = self._monotonic() + self.cleanup_timeout

        # A timed-out systemd-run may still have a start request in flight.
        # Do not treat LoadState=not-found as proof of cleanup until the unit
        # has appeared at least once: the delayed request could create it later.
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
            if load_state == "not-found" and expected_control_group is not None:
                self._verify_cgroup_empty(expected_control_group)
                return
            if load_state != "not-found":
                raise SystemdCommandError(f"LoadState inattendu pour {unit_name}: {load_state!r}")
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise SystemdCommandError(
                    f"expiration en attendant l'apparition de l'unité {unit_name}"
                )
            self._sleep(min(self.poll_interval, remaining))

        # Keep the cgroup path before stopping: systemd may clear ControlGroup
        # after the transient unit becomes terminal and is unloaded.
        control_group = values["ControlGroup"]
        if not control_group:
            raise SystemdCommandError(f"ControlGroup indisponible avant nettoyage de {unit_name}")
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise SystemdCommandError("ControlGroup invalide avant nettoyage")
        if expected_control_group and expected_control_group != control_group:
            raise SystemdCommandError(
                "ControlGroup modifié pendant le nettoyage du démarrage partiel"
            )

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
            values = self._show(
                unit_name,
                ("LoadState", "ActiveState"),
                timeout=remaining,
            )
            if values["LoadState"] == "loaded" and values["ActiveState"] in {
                "inactive",
                "failed",
            }:
                self._verify_cgroup_empty(control_group)
                return
            if values["LoadState"] == "not-found" and expected_control_group is not None:
                self._verify_cgroup_empty(expected_control_group)
                return
            raise
        self._wait_for_terminal(unit_name, deadline=deadline)
        self._verify_cgroup_empty(control_group)

    def start_worker(
        self,
        *,
        unit_name: str,
        supervisor_unit: str,
        command: Sequence[str],
        memory_max_bytes: int,
        readiness_server: ReadinessReceiver,
        expected_instance_id: str,
        expected_token: str,
    ) -> SystemdServiceWorkerLifecycle:
        """Start a worker and return a handle only after authenticated readiness."""
        self._validate_unit_name(unit_name)
        self._validate_unit_name(supervisor_unit)
        if unit_name == supervisor_unit:
            raise ValueError("l'unité worker et l'unité superviseur doivent être distinctes")
        if memory_max_bytes <= 0:
            raise ValueError("memory_max_bytes doit être strictement positif")
        if not command or any(not part or "\x00" in part for part in command):
            raise ValueError("command doit contenir des arguments non vides et sans NUL")
        self._validate_readiness_value(expected_instance_id, "instance_id", maximum=256)
        self._validate_readiness_value(expected_token, "token", maximum=512)

        supervisor_cgroup = self._supervisor_cgroup(supervisor_unit)
        args = [
            self.systemd_run,
            "--user",
            "--quiet",
            "--no-block",
            f"--unit={unit_name}",
            "--property=Type=exec",
            "--property=Restart=no",
            "--property=KillMode=control-group",
            f"--property=JobTimeoutSec={self.cleanup_timeout}s",
            f"--property=JobRunningTimeoutSec={self.startup_timeout}s",
            f"--property=TimeoutStartSec={self.startup_timeout}s",
            f"--property=MemoryMax={memory_max_bytes}",
            "--property=MemorySwapMax=0",
            f"--property=BindsTo={supervisor_unit}",
            f"--property=After={supervisor_unit}",
            "--",
            *command,
        ]
        try:
            self._run(args)
        except subprocess.TimeoutExpired as error:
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
                properties = self._worker_properties(unit_name)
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
                        expected_instance_id=expected_instance_id,
                        expected_token=expected_token,
                        expected_worker_unit=unit_name,
                        lifecycle=worker_lifecycle,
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
