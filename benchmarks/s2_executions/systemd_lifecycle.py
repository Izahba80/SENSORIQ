"""Lifecycle adapter for a worker owned by a transient systemd .service.

The adapter is intentionally isolated: Supervisor.spawn() does not use it yet.
All systemctl calls are injected through a tiny runner protocol so unit tests
remain deterministic and do not require a live systemd manager.
"""

from __future__ import annotations

import os
import stat
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import ClassVar, Protocol

from benchmarks.s2_executions.systemd_properties import (
    SystemdPropertyError,
    SystemdUnitProperties,
    parse_unit_properties,
    validate_worker_properties,
)


class SystemdCommandError(RuntimeError):
    """Raised when a systemctl command fails or returns invalid state."""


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


class SystemdServiceWorkerLifecycle:
    """Lifecycle adapter for one transient systemd service.

    This backend exposes cgroup memory.current separately; it does not implement
    the generic RSS measurement contract used by the current Popen supervisor.
    """

    _SHOW_PROPERTIES = (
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

    _ACTIVE_STATES: ClassVar[frozenset[str]] = frozenset(
        {"active", "activating", "deactivating", "reloading"}
    )
    _TERMINAL_STATES: ClassVar[frozenset[str]] = frozenset({"inactive", "failed"})

    def __init__(
        self,
        unit_name: str,
        control_group: str,
        *,
        main_pid: int,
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
        if main_pid <= 0:
            raise ValueError("main_pid doit être strictement positif")
        if expected_memory_max_bytes <= 0:
            raise ValueError("expected_memory_max_bytes doit être strictement positif")
        if command_timeout <= 0 or poll_interval <= 0:
            raise ValueError("les délais doivent être strictement positifs")
        self.unit_name = unit_name
        self.control_group = control_group
        self._main_pid = main_pid
        self.expected_supervisor_unit = expected_supervisor_unit
        self.expected_memory_max_bytes = expected_memory_max_bytes
        self.runner = runner or SubprocessSystemdRunner()
        self.cgroup_root = cgroup_root
        self.proc_root = proc_root
        self.command_timeout = command_timeout
        self.poll_interval = poll_interval
        self._monotonic = monotonic
        self._sleep = sleep

    def _run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        effective_timeout = (
            self.command_timeout if timeout is None else min(self.command_timeout, timeout)
        )
        if effective_timeout <= 0:
            raise subprocess.TimeoutExpired(args, effective_timeout)
        result = self.runner.run(args, timeout=effective_timeout)
        if result.returncode != 0:
            detail = result.stderr.strip() or result.stdout.strip() or "erreur systemctl"
            raise SystemdCommandError(f"{' '.join(args)}: {detail}")
        return result

    def _properties(self, *, timeout: float | None = None) -> SystemdUnitProperties:
        args = [
            "systemctl",
            "--user",
            "show",
            self.unit_name,
            "--no-pager",
            *(f"--property={name}" for name in self._SHOW_PROPERTIES),
        ]
        try:
            properties = parse_unit_properties(self._run(args, timeout=timeout).stdout)
            if properties.control_group and properties.control_group != self.control_group:
                raise SystemdPropertyError(
                    "ControlGroup retourné par systemd différent du cgroup configuré"
                )
            if properties.active_state == "active":
                if properties.sub_state != "running":
                    raise SystemdPropertyError(
                        "ActiveState=active incohérent avec "
                        f"SubState={properties.sub_state!r} pour un worker Type=exec"
                    )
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

    @staticmethod
    def _terminal_returncode(properties: SystemdUnitProperties) -> int:
        """Translate systemd's CLD_* result into subprocess/Popen return-code form."""
        if properties.exec_main_code == 1:  # CLD_EXITED
            return properties.exec_main_status
        if properties.exec_main_code in {2, 3}:  # CLD_KILLED or CLD_DUMPED
            if properties.exec_main_status <= 0:
                raise SystemdCommandError("ExecMainStatus doit être un numéro de signal positif")
            return -properties.exec_main_status
        if properties.exec_main_code == 0:
            raise SystemdCommandError(
                "ExecMainCode=0 indique qu'aucun code de terminaison exploitable "
                "n'est disponible pour l'unité systemd"
            )
        raise SystemdCommandError(
            f"ExecMainCode systemd non pris en charge: {properties.exec_main_code}"
        )

    @property
    def pid(self) -> int:
        """PID racine stable, conservé même après le passage de MainPID à zéro."""
        return self._main_pid

    @property
    def returncode(self) -> int | None:
        properties = self._properties()
        if properties.active_state in self._ACTIVE_STATES:
            return None
        if properties.active_state in self._TERMINAL_STATES:
            return self._terminal_returncode(properties)
        raise SystemdCommandError(
            f"ActiveState systemd inattendu pour {self.unit_name}: {properties.active_state!r}"
        )

    def alive(self) -> bool:
        properties = self._properties()
        if properties.active_state in self._ACTIVE_STATES:
            return True
        if properties.active_state in self._TERMINAL_STATES:
            return False
        raise SystemdCommandError(
            f"ActiveState systemd inattendu pour {self.unit_name}: {properties.active_state!r}"
        )

    def wait(self, timeout: float | None = None) -> int:
        # Like subprocess.Popen.wait(), timeout=None has no overall deadline.
        deadline = None if timeout is None else self._monotonic() + max(timeout, 0.0)
        while True:
            remaining: float | None = None
            if deadline is not None:
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(self.unit_name, timeout)
            try:
                properties = self._properties(timeout=remaining)
            except subprocess.TimeoutExpired as error:
                if deadline is not None:
                    raise subprocess.TimeoutExpired(self.unit_name, timeout) from error
                raise
            if deadline is not None and self._monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self.unit_name, timeout)
            if properties.active_state in self._TERMINAL_STATES:
                return self._terminal_returncode(properties)
            if properties.active_state not in self._ACTIVE_STATES:
                raise SystemdCommandError(
                    f"ActiveState systemd inattendu pour {self.unit_name}: "
                    f"{properties.active_state!r}"
                )
            if deadline is None:
                self._sleep(self.poll_interval)
                continue
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                raise subprocess.TimeoutExpired(self.unit_name, timeout)
            self._sleep(min(self.poll_interval, remaining))

    def terminate(self) -> None:
        try:
            self._run(["systemctl", "--user", "stop", self.unit_name])
        except SystemdCommandError:
            # Stop is idempotent for an already inactive unit; preserve all other errors.
            properties = self._properties()
            if properties.active_state not in {"inactive", "failed"}:
                raise

    def contains(self, pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            lines = (self.proc_root / str(pid) / "cgroup").read_text(encoding="utf-8").splitlines()
        except (FileNotFoundError, PermissionError):
            return False
        unified_groups = [line[3:] for line in lines if line.startswith("0::")]
        if len(unified_groups) != 1:
            raise SystemdCommandError(
                f"entrée cgroup v2 absente ou ambiguë pour le PID {pid}"
            )

        actual_cgroup = unified_groups[0]
        if not actual_cgroup.startswith("/") or ".." in actual_cgroup.split("/"):
            raise SystemdCommandError(f"chemin cgroup invalide pour le PID {pid}")

        normalized = actual_cgroup.rstrip("/") or "/"
        return normalized == self.control_group or normalized.startswith(
            self.control_group.rstrip("/") + "/"
        )

    def active_processes(self) -> int:
        """Count processes in the worker cgroup and every nested cgroup.

        A missing worker cgroup means the unit has already been removed. Once
        the root exists, however, every cgroup must expose a readable and
        well-formed cgroup.procs file; partial results are never reported.
        """
        root = self.cgroup_root / self.control_group.lstrip("/")
        try:
            root_mode = root.lstat().st_mode
        except FileNotFoundError:
            return 0
        except OSError as error:
            raise SystemdCommandError(
                f"accès au cgroup worker impossible: {root}: {error}"
            ) from error
        if stat.S_ISLNK(root_mode) or not stat.S_ISDIR(root_mode):
            raise SystemdCommandError(f"répertoire cgroup worker invalide: {root}")

        pending = [root]
        process_ids: set[int] = set()
        while pending:
            directory = pending.pop()
            process_file_found = False
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if entry.is_symlink():
                            raise SystemdCommandError(
                                f"lien symbolique inattendu dans le cgroup worker: {entry.path}"
                            )
                        if entry.name == "cgroup.procs":
                            if not entry.is_file(follow_symlinks=False):
                                raise SystemdCommandError(
                                    f"fichier cgroup.procs invalide: {entry.path}"
                                )
                            process_file_found = True
                            try:
                                values = Path(entry.path).read_text(encoding="ascii").splitlines()
                            except (OSError, UnicodeError) as error:
                                raise SystemdCommandError(
                                    f"lecture de cgroup.procs impossible: {entry.path}: {error}"
                                ) from error
                            for value in values:
                                if not value.isascii() or not value.isdecimal():
                                    raise SystemdCommandError(
                                        f"cgroup.procs invalide: {entry.path}"
                                    )
                                pid = int(value)
                                if pid <= 0:
                                    raise SystemdCommandError(
                                        f"PID non positif dans cgroup.procs: {entry.path}"
                                    )
                                process_ids.add(pid)
                        elif entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
            except SystemdCommandError:
                raise
            except OSError as error:
                raise SystemdCommandError(
                    f"parcours du cgroup worker impossible: {directory}: {error}"
                ) from error

            if not process_file_found:
                raise SystemdCommandError(
                    f"fichier cgroup.procs absent du cgroup worker: {directory}"
                )

        return len(process_ids)

    def cgroup_memory_usage_mb(self) -> float:
        """Return cgroup v2 memory.current (resident memory plus accounted cache), in MiB."""
        path = self.cgroup_root / self.control_group.lstrip("/") / "memory.current"
        try:
            current_bytes = int(path.read_text(encoding="ascii").strip())
        except (OSError, ValueError) as error:
            raise SystemdCommandError(f"lecture memory.current impossible: {path}") from error
        if current_bytes < 0:
            raise SystemdCommandError("memory.current ne peut pas être négatif")
        return current_bytes / (1024 * 1024)

    def close(self) -> None:
        """No local handles exist; intentionally does not stop or forget the unit."""
