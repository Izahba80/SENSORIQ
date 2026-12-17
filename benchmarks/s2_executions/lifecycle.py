"""Contrat de cycle de vie indépendant du mécanisme de lancement des workers."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import psutil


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
        """Nombre de processus actifs dans le périmètre géré."""

    def rss_memory_usage_mb(self) -> float:
        """Retourne la somme RSS du périmètre géré, en Mio."""

    def close(self) -> None:
        """Libère les ressources backend après l'arrêt du worker."""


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

    def rss_memory_usage_mb(self) -> float:
        """Mesure la somme RSS de l'arbre pour le backend Popen actuel."""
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
        return total / (1024 * 1024)

    def close(self) -> None:
        """Libère le confinement et les flux Popen; ne décide pas seul de tuer le worker."""
        try:
            self.containment.close()
        finally:
            for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
                if stream is not None and not stream.closed:
                    stream.close()
