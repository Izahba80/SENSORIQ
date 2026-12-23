"""Confinement des processus sous POSIX (Linux, macOS)."""

from __future__ import annotations

import sys

if sys.platform == "win32":  # pragma: no cover
    msg = "module réservé à POSIX"
    raise ImportError(msg)

import contextlib
import ctypes
import os
import signal
import subprocess
from pathlib import Path
from typing import Any

import psutil  # type: ignore[import-untyped]

START_MODE = "nouveau groupe de processus créé par le fils avant exec (pas de fenêtre)"


def popen_kwargs() -> dict[str, Any]:
    """Un groupe de processus par worker : l'arrêt vise tout le groupe, fils compris."""
    return {"start_new_session": True}


def spawn(cmd: list[str], *, cwd: Path, stdout: Any) -> subprocess.Popen[bytes]:
    """``setsid`` est fait par le fils AVANT exec : il est dans son groupe dès son 1er instant."""
    return subprocess.Popen(  # noqa: S603  (commande construite par le banc, sans entrée externe)
        cmd, cwd=cwd, stdout=stdout, stderr=subprocess.STDOUT, start_new_session=True
    )


def resume(popen: subprocess.Popen[bytes]) -> None:
    """Rien à faire : le processus n'a jamais été suspendu."""
    return None


class Containment:
    """Groupe de processus d'un worker (le pgid vaut le pid grâce à ``start_new_session``).

    Les limites mémoire POSIX ne sont pas posées par le conteneur : RLIMIT_AS est appliquée
    par le worker lui-même (voir ``apply_address_space_limit``).
    """

    def __init__(
        self,
        process_memory_limit_mb: int | None = None,
        aggregate_memory_limit_mb: int | None = None,
    ) -> None:
        self._pgid: int | None = None

    def attach(self, pid: int) -> None:
        self._pgid = pid

    def contains(self, pid: int) -> bool:
        try:
            return self._pgid is not None and os.getpgid(pid) == self._pgid
        except ProcessLookupError:
            return False

    def active_processes(self) -> int:
        """Compte le groupe ; renvoie -1 si l'inventaire ou les permissions sont incertains."""
        if self._pgid is None:
            return -1
        count = 0
        try:
            processes = psutil.process_iter(["pid", "status"], ad_value=None)
            for proc in processes:
                try:
                    pid = proc.info["pid"]
                    status = proc.info["status"]
                    if pid is None or status is None:
                        return -1
                    if status == psutil.STATUS_ZOMBIE:
                        continue
                    try:
                        process_group = os.getpgid(pid)
                    except ProcessLookupError:
                        continue
                    except PermissionError:
                        return -1
                    if process_group == self._pgid:
                        count += 1
                except psutil.NoSuchProcess:
                    continue
                except (psutil.AccessDenied, PermissionError):
                    return -1
        except (psutil.Error, OSError):
            return -1
        return count

    def kill_tree(self) -> None:
        if self._pgid is not None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(self._pgid, signal.SIGKILL)

    def close(self) -> None:
        return None


def _kill_process_group(_signum: int, _frame: Any) -> None:
    """À la mort du parent, arrêter le worker et tous les fils restés dans son groupe."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(os.getpgrp(), signal.SIGKILL)


def die_with_parent() -> bool:
    """Linux : la mort du parent déclenche l'arrêt du groupe de processus du worker.

    PR_SET_PDEATHSIG envoie SIGTERM au worker. Son gestionnaire tue immédiatement son
    groupe POSIX, descendants compris, avec SIGKILL. Les descendants qui créent leur propre
    session/groupe échappent à cette garantie. Le superviseur doit lancer le worker depuis
    son thread principal : le signal noyau est lié au thread parent.
    """
    if not sys.platform.startswith("linux"):
        return False
    parent_pid = os.getppid()
    if parent_pid <= 1:
        return False

    try:
        previous_handler = signal.signal(signal.SIGTERM, _kill_process_group)
    except ValueError:
        # Python n'autorise l'installation d'un gestionnaire que depuis le thread principal.
        return False

    libc = ctypes.CDLL(None, use_errno=True)
    pr_set_pdeathsig = 1
    ok = libc.prctl(pr_set_pdeathsig, int(signal.SIGTERM), 0, 0, 0) == 0
    if not ok or os.getppid() != parent_pid:
        with contextlib.suppress(ValueError):
            signal.signal(signal.SIGTERM, previous_handler)
        return False
    return True


def suppress_crash_dialogs() -> None:
    """Sans objet sous POSIX."""
    return None


def apply_address_space_limit(limit_mb: int) -> None:
    """RLIMIT_AS : limite l'espace d'adressage VIRTUEL, PAR PROCESSUS (hérité par les fils)."""
    import resource

    limit = limit_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def cgroup_probe() -> dict[str, Any]:
    """Ce que le système offre pour une limite mémoire par cgroup v2 (sonde, sans l'utiliser)."""
    import shutil

    info: dict[str, Any] = {"systemd_run": shutil.which("systemd-run") is not None}
    controllers = Path("/sys/fs/cgroup/cgroup.controllers")
    info["cgroup_v2"] = controllers.exists()
    if controllers.exists():
        info["memory_controller"] = "memory" in controllers.read_text().split()
    own = Path("/proc/self/cgroup")
    if own.exists():
        path = own.read_text().strip().split(":")[-1]
        directory = Path("/sys/fs/cgroup") / path.lstrip("/")
        info["own_cgroup_writable"] = os.access(directory, os.W_OK)
    return info
