"""Shared safety helpers for direct systemd runtime probes."""

from __future__ import annotations

import math
import os
import stat
import time
from pathlib import Path

from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    inspect_supervisor_identity,
)


def inspect_running_supervisor_identity(
    generation_id: str,
    *,
    expected_main_pid: int,
    timeout_s: float = 5.0,
) -> SupervisorIdentity:
    """Wait for and inspect the active systemd owner matching the probe marker."""
    if type(expected_main_pid) is not int or expected_main_pid <= 1:
        raise ValueError("expected_main_pid doit être un PID strictement supérieur à 1")
    if (
        isinstance(timeout_s, bool)
        or not isinstance(timeout_s, (int, float))
        or not math.isfinite(timeout_s)
        or timeout_s <= 0
    ):
        raise ValueError("timeout_s doit être fini et strictement positif")

    deadline = time.monotonic() + float(timeout_s)
    last_error: SupervisorIdentityError | None = None
    while True:
        try:
            identity = inspect_supervisor_identity(generation_id)
            if identity.main_pid != expected_main_pid:
                raise SupervisorIdentityError(
                    "MainPID systemd différent du PID publié par le superviseur de test"
                )
            return identity
        except SupervisorIdentityError as error:
            last_error = error

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SupervisorIdentityError(
                "identité systemd du superviseur de test indisponible avant échéance"
            ) from last_error
        time.sleep(min(0.05, remaining))


def prepare_private_worker_log(path: Path) -> Path:
    """Create a new, owner-only worker log under an owner-only directory."""
    if not isinstance(path, Path) or not path.is_absolute():
        raise ValueError("le chemin du journal doit être absolu")
    if not hasattr(os, "geteuid"):
        raise RuntimeError("UID effectif indisponible pour sécuriser le journal")
    try:
        parent = path.parent.lstat()
    except OSError as error:
        raise RuntimeError("répertoire parent du journal inaccessible") from error
    if (
        stat.S_ISLNK(parent.st_mode)
        or not stat.S_ISDIR(parent.st_mode)
        or parent.st_uid != os.geteuid()
        or stat.S_IMODE(parent.st_mode) & 0o077
    ):
        raise RuntimeError("répertoire parent du journal non privé ou non possédé")

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid():
            raise RuntimeError("le journal worker doit être un fichier régulier possédé")
        os.fchmod(descriptor, 0o600)
    except BaseException:
        os.close(descriptor)
        path.unlink(missing_ok=True)
        raise
    else:
        os.close(descriptor)
    return path
