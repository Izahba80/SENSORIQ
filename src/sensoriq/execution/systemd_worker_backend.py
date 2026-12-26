"""Opt-in systemd .service backend for one worker per unit."""

from __future__ import annotations

import os
import secrets
import stat
import sys
import uuid
from pathlib import Path

from sensoriq.execution.readiness_transport import UnixReadinessServer
from sensoriq.execution.supervisor_identity import (
    SupervisorIdentity,
    verify_supervisor_process_identity,
)
from sensoriq.execution.systemd_controller import SystemdWorkerController
from sensoriq.execution.systemd_lifecycle import SystemdServiceWorkerLifecycle
from sensoriq.execution.worker_backend import WorkerLaunchSpec


def _effective_uid() -> int:
    """Read the POSIX effective UID without assuming the API exists on Windows."""
    getter = getattr(os, "geteuid", None)
    if not callable(getter):
        raise RuntimeError("geteuid est requis par le backend systemd")
    return int(getter())


def _set_descriptor_mode(descriptor: int, mode: int) -> None:
    """Set descriptor permissions when the host exposes POSIX fchmod."""
    setter = getattr(os, "fchmod", None)
    if not callable(setter):
        raise RuntimeError("fchmod est requis par le backend systemd")
    setter(descriptor, mode)


class SystemdWorkerBackend:
    """Launch workers as generation-bound transient services and authenticate readiness.

    This backend is opt-in. The caller must supply the immutable identity of the
    systemd-owned Supervisor and an explicit per-worker MemoryMax in bytes.
    """

    supervisor_identity: SupervisorIdentity
    memory_max_bytes: int
    controller: SystemdWorkerController

    def __init__(
        self,
        supervisor_identity: SupervisorIdentity,
        *,
        memory_max_bytes: int,
        controller: SystemdWorkerController | None = None,
    ) -> None:
        if not sys.platform.startswith("linux"):
            raise RuntimeError("SystemdWorkerBackend est disponible uniquement sous Linux")
        if not isinstance(supervisor_identity, SupervisorIdentity):
            raise TypeError("SupervisorIdentity est obligatoire pour le backend systemd")
        if type(memory_max_bytes) is not int or memory_max_bytes <= 0:
            raise ValueError("memory_max_bytes doit être un entier strictement positif")
        self.supervisor_identity: SupervisorIdentity = supervisor_identity
        self.memory_max_bytes: int = memory_max_bytes
        self.controller: SystemdWorkerController = (
            controller if controller is not None else SystemdWorkerController()
        )

    @staticmethod
    def _write_token_file(directory: Path, token: str) -> Path:
        directory_info = directory.lstat()
        if (
            not stat.S_ISDIR(directory_info.st_mode)
            or stat.S_ISLNK(directory_info.st_mode)
            or directory_info.st_uid != _effective_uid()
            or stat.S_IMODE(directory_info.st_mode) != 0o700
        ):
            raise RuntimeError("répertoire de readiness non privé")
        token_path = directory / "readiness.token"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(token_path, flags, 0o600)
        try:
            _set_descriptor_mode(descriptor, 0o600)
            payload = token.encode("ascii")
            written = os.write(descriptor, payload)
            if written != len(payload):
                raise OSError("écriture incomplète du jeton readiness")
            os.fsync(descriptor)
        except BaseException:
            os.close(descriptor)
            token_path.unlink(missing_ok=True)
            raise
        else:
            os.close(descriptor)
        return token_path

    @staticmethod
    def _remove_token_file(path: Path) -> None:
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISREG(info.st_mode) and info.st_uid == _effective_uid():
            path.unlink()

    @staticmethod
    def _prepare_log_file(path: Path) -> None:
        if not path.is_absolute():
            raise ValueError("log_path doit être absolu pour systemd")
        parent = path.parent.lstat()
        if (
            not stat.S_ISDIR(parent.st_mode)
            or stat.S_ISLNK(parent.st_mode)
            or parent.st_uid != _effective_uid()
        ):
            raise RuntimeError("répertoire de journal worker invalide ou non possédé")
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags, 0o600)
        try:
            info = os.fstat(descriptor)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != _effective_uid():
                raise RuntimeError("fichier de journal worker invalide")
            _set_descriptor_mode(descriptor, 0o600)
        finally:
            os.close(descriptor)

    def launch(self, spec: WorkerLaunchSpec) -> SystemdServiceWorkerLifecycle:
        """Start one worker unit, wait for v3 readiness and return the systemd lifecycle."""
        identity = self.supervisor_identity
        if spec.worker_id != spec.worker_id.lower() or len(spec.worker_id) != 32:
            raise ValueError("worker_id doit être un UUID hexadécimal de 32 caractères")
        if any(character not in "0123456789abcdef" for character in spec.worker_id):
            raise ValueError("worker_id doit être un UUID hexadécimal de 32 caractères")
        if spec.os_mechanism in {"job_process_memory", "job_aggregate_memory"}:
            raise ValueError(
                "les mécanismes Job Object ne sont pas pris en charge par le backend systemd"
            )
        if spec.os_mechanism not in {"none", "rlimit_as"}:
            raise ValueError("os_mechanism non pris en charge par le backend systemd")
        if spec.os_mechanism == "none" and spec.os_limit_mb != 0:
            raise ValueError("os_limit_mb doit être nul lorsque os_mechanism=none")

        verify_supervisor_process_identity(
            identity,
            proc_root=self.controller.proc_root,
        )
        self._prepare_log_file(spec.log_path)
        unit_name = identity.worker_unit_name(spec.worker_id)
        token = secrets.token_urlsafe(32)
        instance_id = uuid.uuid4().hex
        token_path: Path | None = None
        with UnixReadinessServer(timeout=self.controller.startup_timeout) as readiness:
            try:
                token_path = self._write_token_file(readiness.socket_path.parent, token)
                # systemd unit dependency and KillMode own parent-death cleanup.
                # Do not combine the systemd backend with the legacy PDEATHSIG flag.
                command = [
                    *(argument for argument in spec.command if argument != "--die-with-parent"),
                    "--readiness-generation-id",
                    identity.generation_id,
                    "--readiness-worker-uuid",
                    spec.worker_id,
                    "--readiness-worker-unit",
                    unit_name,
                    "--readiness-instance-id",
                    instance_id,
                    "--readiness-socket",
                    str(readiness.socket_path),
                    "--readiness-token-file",
                    str(token_path),
                ]
                lifecycle = self.controller.start_worker(
                    unit_name=unit_name,
                    supervisor_unit=identity.unit_name,
                    supervisor_identity=identity,
                    command=command,
                    working_directory=spec.cwd,
                    log_path=spec.log_path,
                    memory_max_bytes=self.memory_max_bytes,
                    readiness_server=readiness,
                    generation_id=identity.generation_id,
                    worker_uuid=spec.worker_id,
                    expected_instance_id=instance_id,
                    expected_token=token,
                )
                try:
                    verify_supervisor_process_identity(
                        identity,
                        proc_root=self.controller.proc_root,
                    )
                except Exception as identity_error:
                    lifecycle.terminate()
                    if not lifecycle.wait_for_empty(self.controller.cleanup_timeout):
                        raise RuntimeError(
                            "identité superviseur perdue et cgroup worker non vidé"
                        ) from identity_error
                    lifecycle.close()
                    raise
                return lifecycle
            finally:
                if token_path is not None:
                    self._remove_token_file(token_path)
