"""Contrat de cycle de vie indépendant du mécanisme de lancement des workers."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Protocol


class WorkerLifecycle(Protocol):
    """Opérations minimales requises par le superviseur sur un worker."""

    @property
    def pid(self) -> int: ...

    @property
    def returncode(self) -> int | None: ...

    def alive(self) -> bool: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def terminate(self) -> None: ...

    def close(self) -> None: ...


@dataclass
class PopenWorkerLifecycle:
    """Adaptateur du cycle de vie actuel basé sur subprocess.Popen."""

    process: subprocess.Popen[bytes]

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
        """Tue le processus ; le confinement reste responsable de l'arbre complet."""
        self.process.kill()

    def close(self) -> None:
        """Libère les flux Popen éventuellement ouverts."""
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream is not None and not stream.closed:
                stream.close()
