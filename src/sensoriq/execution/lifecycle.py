"""Contrat de cycle de vie indépendant du mécanisme de lancement des workers."""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import psutil  # type: ignore[import-untyped]


class ContainmentStateError(RuntimeError):
    """Le backend ne peut pas établir de manière fiable l'état du confinement."""


class ContainmentNotEmptyError(RuntimeError):
    """Le confinement contient encore au moins un processus actif."""


class WorkerExitStatusUnavailableError(RuntimeError):
    """Le worker est terminé, mais le backend ne peut pas fournir son code de sortie."""


class WorkerLifecycle(Protocol):
    """Opérations requises par le superviseur, indépendantes du backend."""

    @property
    def pid(self) -> int: ...

    @property
    def returncode(self) -> int | None: ...

    def alive(self) -> bool: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def terminate(self) -> None:
        """Arrête le worker et tous ses descendants gérés par le backend."""

    def contains(self, pid: int) -> bool:
        """Indique si le PID appartient au périmètre géré."""

    def active_processes(self) -> int:
        """Nombre d'actifs ; -1 signifie que le backend ne peut pas le déterminer."""

    def wait_for_empty(self, timeout: float) -> bool:
        """Attend que le confinement soit vide ; False signifie délai dépassé."""

    def memory_usage_mb(self) -> float:
        """Retourne la mémoire résidente du périmètre géré, en Mio."""

    def close(self) -> None:
        """Libère les ressources backend uniquement après confirmation du confinement vide."""


class WorkerContainment(Protocol):
    """Opérations de confinement nécessaires à l'adaptateur Popen."""

    def contains(self, pid: int) -> bool: ...

    def active_processes(self) -> int: ...

    def kill_tree(self) -> None: ...

    def close(self) -> None: ...


@dataclass
class PopenWorkerLifecycle:
    """Adaptateur Popen qui possède aussi le confinement du processus."""

    process: subprocess.Popen[bytes]
    containment: WorkerContainment
    memory_reader: Callable[[int], float] | None = None
    _containment_closed: bool = field(default=False, init=False, repr=False, compare=False)
    _closed: bool = field(default=False, init=False, repr=False, compare=False)

    @property
    def memory_usage_source(self) -> str:
        """Identify the process-tree RSS metric returned by memory_usage_mb()."""
        return "process_tree_rss"

    @property
    def pid(self) -> int:
        return self.process.pid

    @property
    def returncode(self) -> int | None:
        return self.process.returncode

    def alive(self) -> bool:
        return self.process.poll() is None

    def wait(self, timeout: float | None = None) -> int:
        return self.process.wait(timeout=timeout)

    def terminate(self) -> None:
        """Arrête tout le périmètre confiné, puis force le processus racine si nécessaire."""
        try:
            self.containment.kill_tree()
        finally:
            if self.process.poll() is None:
                self.process.kill()

    def contains(self, pid: int) -> bool:
        return self.containment.contains(pid)

    def active_processes(self) -> int:
        return self.containment.active_processes()

    def wait_for_empty(self, timeout: float, poll_interval: float = 0.05) -> bool:
        """Attend un décompte fiable de zéro ; un état inconnu échoue immédiatement."""
        if timeout < 0:
            raise ValueError("timeout doit être positif ou nul")
        if poll_interval <= 0:
            raise ValueError("poll_interval doit être strictement positif")
        deadline = time.monotonic() + timeout
        while True:
            active = self.active_processes()
            if type(active) is not int:
                raise ContainmentStateError(
                    f"compteur de confinement invalide : {type(active).__name__}"
                )
            if active < 0:
                raise ContainmentStateError("état du confinement inconnu")
            if active == 0:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(poll_interval, remaining))

    def memory_usage_mb(self) -> float:
        """Mesure RSS de l'arbre pour le backend Popen actuel."""
        if self.memory_reader is not None:
            return self.memory_reader(self.pid)
        try:
            process = psutil.Process(self.pid)
            total = process.memory_info().rss
            for child in process.children(recursive=True):
                try:
                    total += child.memory_info().rss
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return 0.0
        return float(total / (1024 * 1024))

    def close(self) -> None:
        """Libère le backend une seule fois, après confirmation du confinement vide."""
        if self._closed:
            return
        if not self._containment_closed:
            active = self.active_processes()
            if type(active) is not int:
                raise ContainmentStateError(
                    f"fermeture refusée : compteur invalide ({type(active).__name__})"
                )
            if active < 0:
                raise ContainmentStateError("fermeture refusée : état du confinement inconnu")
            if active > 0:
                raise ContainmentNotEmptyError(
                    f"fermeture refusée : {active} processus encore actifs dans le confinement"
                )
            self.containment.close()
            self._containment_closed = True
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream is not None and not stream.closed:
                stream.close()
        self._closed = True
