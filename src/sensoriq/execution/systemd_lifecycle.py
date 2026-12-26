"""Lifecycle adapter for a worker owned by a transient systemd .service.

The opt-in SystemdWorkerBackend returns this adapter through the injectable
Supervisor worker backend. All systemctl calls use an injected runner protocol
so unit tests remain deterministic and do not require a live systemd manager.
"""

from __future__ import annotations

import math
import os
import stat
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Protocol

from sensoriq.execution.lifecycle import (
    ContainmentNotEmptyError,
    WorkerExitStatusUnavailableError,
)
from sensoriq.execution.systemd_properties import (
    SystemdPropertyError,
    SystemdUnitProperties,
    parse_show_output,
    parse_unit_properties,
    validate_worker_properties,
)


class SystemdCommandError(RuntimeError):
    """Raised when a systemctl command fails or returns invalid state."""


class SystemdInvocationError(SystemdCommandError):
    """Raised when systemctl itself returns a non-zero exit status."""


class SystemdExitStatusUnavailableError(SystemdCommandError, WorkerExitStatusUnavailableError):
    """The systemd unit is terminal, but ExecMainCode has no termination record."""


class SystemdCommandRunner(Protocol):
    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]: ...


class SubprocessSystemdRunner:
    """Production command runner; arguments are passed without a shell."""

    def run(self, args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        # The command is assembled from fixed systemctl verbs and a validated unit name.
        return subprocess.run(  # noqa: S603
            list(args),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )


_TERMINAL_STATES = frozenset({"inactive", "failed"})
_NONTERMINAL_STATES = frozenset({"active", "activating", "deactivating"})
_KNOWN_STATES = _TERMINAL_STATES | _NONTERMINAL_STATES


def count_cgroup_processes(cgroup_dir: Path) -> int | None:
    """Count processes in this cgroup and all nested cgroups.

    None means the cgroup directory has disappeared. A present directory
    without its root cgroup.procs file is an unknown state, not zero.
    """
    try:
        mode = cgroup_dir.stat().st_mode
    except FileNotFoundError:
        return None
    except OSError as error:
        raise SystemdCommandError(
            f"inspection du cgroup impossible: {cgroup_dir}: {error}"
        ) from error
    if not stat.S_ISDIR(mode):
        raise SystemdCommandError(f"le chemin cgroup n'est pas un répertoire: {cgroup_dir}")

    process_files: list[Path] = []
    walk_errors: list[OSError] = []
    for directory, subdirectories, filenames in os.walk(
        cgroup_dir, topdown=True, followlinks=False, onerror=walk_errors.append
    ):
        current = Path(directory)
        if "cgroup.procs" not in filenames:
            raise SystemdCommandError(f"fichier cgroup.procs absent: {current / 'cgroup.procs'}")
        if any((current / name).is_symlink() for name in subdirectories):
            raise SystemdCommandError(f"sous-répertoire symbolique dans le cgroup: {current}")
        process_files.append(current / "cgroup.procs")
    if walk_errors:
        try:
            cgroup_dir.stat()
        except FileNotFoundError:
            return None
        except OSError as error:
            raise SystemdCommandError(
                f"inventaire du cgroup impossible: {cgroup_dir}: {error}"
            ) from error
        raise SystemdCommandError(
            f"inventaire du cgroup impossible: {cgroup_dir}: {walk_errors[0]}"
        ) from walk_errors[0]

    total = 0
    for process_file in process_files:
        try:
            values = process_file.read_text(encoding="ascii").splitlines()
        except OSError as error:
            raise SystemdCommandError(
                f"lecture cgroup.procs impossible: {process_file}: {error}"
            ) from error
        for value in values:
            value = value.strip()
            if not value:
                continue
            try:
                pid = int(value, 10)
            except ValueError as error:
                raise SystemdCommandError(f"cgroup.procs invalide: {process_file}") from error
            if pid <= 0:
                raise SystemdCommandError(f"PID non positif dans cgroup.procs: {process_file}")
            total += 1
    return total


class SystemdServiceWorkerLifecycle:
    """WorkerLifecycle implementation backed by one transient systemd service."""

    _SHOW_PROPERTIES = (
        "LoadState",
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
        unit_name: str,
        control_group: str,
        *,
        expected_supervisor_unit: str,
        expected_memory_max_bytes: int,
        runner: SystemdCommandRunner | None = None,
        cgroup_root: Path = Path("/sys/fs/cgroup"),
        proc_root: Path = Path("/proc"),
        command_timeout: float = 5.0,
        poll_interval: float = 0.05,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not unit_name.endswith(".service") or "/" in unit_name or not unit_name:
            raise ValueError("unit_name doit être un nom d'unité .service simple")
        if not control_group.startswith("/") or ".." in control_group.split("/"):
            raise ValueError("control_group doit être un chemin cgroup absolu sûr")
        if not expected_supervisor_unit.endswith(".service") or "/" in expected_supervisor_unit:
            raise ValueError("expected_supervisor_unit doit être un nom .service simple")
        if expected_memory_max_bytes <= 0:
            raise ValueError("expected_memory_max_bytes doit être strictement positif")
        if command_timeout <= 0 or poll_interval <= 0:
            raise ValueError("les délais doivent être strictement positifs")
        self.unit_name = unit_name
        self.control_group = control_group
        self.expected_supervisor_unit = expected_supervisor_unit
        self.expected_memory_max_bytes = expected_memory_max_bytes
        self.runner = runner or SubprocessSystemdRunner()
        self.cgroup_root = cgroup_root
        self.proc_root = proc_root
        self.command_timeout = command_timeout
        self.poll_interval = poll_interval
        self._monotonic = monotonic
        self._sleep = sleep
        self._closed = False

    def _ensure_open(self) -> None:
        if self._closed:
            raise SystemdCommandError(f"adaptateur déjà fermé pour {self.unit_name}")

    def _run(self, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self._ensure_open()
        result = self.runner.run(args, timeout=self.command_timeout)
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "erreur systemctl"
            raise SystemdInvocationError(f"{' '.join(args)}: {detail}")
        return result

    def _properties(self) -> SystemdUnitProperties:
        args = [
            "systemctl",
            "--user",
            "show",
            self.unit_name,
            "--no-pager",
            *(f"--property={name}" for name in self._SHOW_PROPERTIES),
        ]
        try:
            output = self._run(args).stdout
            values = parse_show_output(output)
            load_state = values.get("LoadState")
            if load_state == "not-found":
                # systemctl show succeeds for an unloaded transient unit and
                # returns zero/default values for the remaining properties.
                # Route this through the existing cgroup + LoadState double-check.
                raise SystemdInvocationError(f"unit has been unloaded: {self.unit_name}")
            if load_state != "loaded":
                raise SystemdCommandError(
                    f"LoadState systemd invalide pour {self.unit_name}: {load_state!r}"
                )
            properties = parse_unit_properties(output)
            if properties.active_state not in _KNOWN_STATES:
                raise SystemdPropertyError(
                    f"ActiveState systemd inconnu: {properties.active_state!r}"
                )
            if properties.control_group and properties.control_group != self.control_group:
                raise SystemdPropertyError(
                    "ControlGroup retourné par systemd différent du cgroup configuré"
                )
            if properties.active_state == "active":
                validate_worker_properties(
                    properties,
                    expected_supervisor_unit=self.expected_supervisor_unit,
                    expected_memory_max_bytes=self.expected_memory_max_bytes,
                    expected_control_group=self.control_group,
                )
            return properties
        except SystemdPropertyError as error:
            raise SystemdCommandError(
                f"propriétés invalides pour {self.unit_name}: {error}"
            ) from error

    def _unit_is_confirmed_gone(self) -> bool:
        """Wait for cgroup teardown, then prove the unloaded unit is gone."""
        cgroup_dir = self.cgroup_root / self.control_group.lstrip("/")
        # systemd may unload a transient unit just before removing its cgroup.
        # Treat that interval as transitional, not as a fatal lifecycle error.
        # Still fail closed: success requires the cgroup directory to disappear.
        deadline = self._monotonic() + self.command_timeout
        while count_cgroup_processes(cgroup_dir) is not None:
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                return False
            self._sleep(min(self.poll_interval, remaining))

        args = [
            "systemctl",
            "--user",
            "show",
            self.unit_name,
            "--no-pager",
            "--property=LoadState",
        ]
        try:
            result = self.runner.run(args, timeout=self.command_timeout)
        except Exception:
            # A failed confirmation is not evidence that the unit has disappeared.
            return False
        if result.returncode != 0 or result.stdout.strip() != "LoadState=not-found":
            return False

        # Recheck after the systemd query so a concurrently recreated cgroup is
        # never mistaken for a completed cleanup.
        return count_cgroup_processes(cgroup_dir) is None

    def _properties_or_gone(self) -> SystemdUnitProperties | None:
        """Return properties, or None only after proving an unloaded empty unit."""
        try:
            return self._properties()
        except SystemdInvocationError:
            if self._unit_is_confirmed_gone():
                return None
            raise

    @staticmethod
    def _is_terminal(properties: SystemdUnitProperties) -> bool:
        return properties.active_state in _TERMINAL_STATES

    @staticmethod
    def _popen_returncode(properties: SystemdUnitProperties) -> int:
        if properties.exec_main_code == 1:
            return properties.exec_main_status
        if properties.exec_main_code in {2, 3}:
            if properties.exec_main_status <= 0:
                raise SystemdCommandError("ExecMainStatus doit être un numéro de signal positif")
            return -properties.exec_main_status
        if properties.exec_main_code == 0:
            raise SystemdExitStatusUnavailableError(
                "ExecMainCode=0 : aucun code de terminaison disponible"
            )
        raise SystemdCommandError(f"ExecMainCode non pris en charge: {properties.exec_main_code}")

    @property
    def memory_usage_source(self) -> str:
        """Identify memory.current as the source returned by memory_usage_mb()."""
        return "cgroup_memory_current"

    @property
    def pid(self) -> int:
        return self._properties().main_pid

    @property
    def returncode(self) -> int | None:
        properties = self._properties_or_gone()
        if properties is None:
            raise SystemdExitStatusUnavailableError(
                f"unité {self.unit_name} déchargée et cgroup absent : "
                "code de terminaison indisponible"
            )
        if not self._is_terminal(properties):
            return None
        return self._popen_returncode(properties)

    def alive(self) -> bool:
        properties = self._properties_or_gone()
        return properties is not None and not self._is_terminal(properties)

    def wait(self, timeout: float | None = None) -> int:
        if timeout is not None and (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout < 0
        ):
            raise ValueError("timeout doit être un nombre fini positif ou nul")
        deadline = None if timeout is None else self._monotonic() + timeout
        while True:
            properties = self._properties_or_gone()
            if properties is None:
                raise SystemdExitStatusUnavailableError(
                    f"unité {self.unit_name} déchargée et cgroup absent : "
                    "code de terminaison indisponible"
                )
            if self._is_terminal(properties):
                return self._popen_returncode(properties)
            if deadline is not None:
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(
                        self.unit_name, timeout if timeout is not None else 0.0
                    )
                self._sleep(min(self.poll_interval, remaining))
            else:
                self._sleep(self.poll_interval)

    def terminate(self) -> None:
        try:
            self._run(["systemctl", "--user", "stop", self.unit_name])
        except SystemdCommandError:
            properties = self._properties_or_gone()
            if properties is not None and not self._is_terminal(properties):
                raise

    def contains(self, pid: int) -> bool:
        self._ensure_open()
        if pid <= 0:
            return False
        try:
            lines = (self.proc_root / str(pid) / "cgroup").read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return False
        except OSError as error:
            raise SystemdCommandError(
                f"lecture du cgroup du PID {pid} impossible: {error}"
            ) from error
        for line in lines:
            hierarchy, separator, path = line.partition("::")
            if separator and hierarchy == "0":
                normalized = path.rstrip("/") or "/"
                return normalized == self.control_group or normalized.startswith(
                    self.control_group.rstrip("/") + "/"
                )
        return False

    def _process_count(self, properties: SystemdUnitProperties) -> int:
        cgroup_dir = self.cgroup_root / self.control_group.lstrip("/")
        count = count_cgroup_processes(cgroup_dir)
        if count is None:
            if self._is_terminal(properties):
                return 0
            raise SystemdCommandError(
                f"cgroup absent alors que l'unité {self.unit_name} n'est pas terminale"
            )
        return count

    def active_processes(self) -> int:
        properties = self._properties_or_gone()
        if properties is None:
            return 0
        return self._process_count(properties)

    def wait_for_empty(self, timeout: float) -> bool:
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout)
            or timeout < 0
        ):
            raise ValueError("timeout doit être un nombre fini positif ou nul")
        deadline = self._monotonic() + timeout
        while True:
            properties = self._properties_or_gone()
            if properties is None:
                return True
            active = self._process_count(properties)
            if self._is_terminal(properties) and active == 0:
                return True
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                return False
            self._sleep(min(self.poll_interval, remaining))

    def memory_usage_mb(self) -> float:
        self._ensure_open()
        path = self.cgroup_root / self.control_group.lstrip("/") / "memory.current"
        try:
            current_bytes = int(path.read_text(encoding="ascii").strip())
        except (OSError, ValueError) as error:
            raise SystemdCommandError(f"lecture memory.current impossible: {path}") from error
        if current_bytes < 0:
            raise SystemdCommandError("memory.current ne peut pas être négatif")
        return current_bytes / (1024 * 1024)

    def close(self) -> None:
        """Close only after a terminal unit and an empty (or destroyed) cgroup are proven."""
        if self._closed:
            return
        properties = self._properties_or_gone()
        if properties is None:
            self._closed = True
            return
        if not self._is_terminal(properties):
            raise ContainmentNotEmptyError(
                f"fermeture refusée : unité {self.unit_name} encore "
                f"{properties.active_state}/{properties.sub_state}"
            )
        active = self._process_count(properties)
        if active > 0:
            raise ContainmentNotEmptyError(
                f"fermeture refusée : {active} processus encore actifs dans {self.control_group}"
            )
        self._closed = True
