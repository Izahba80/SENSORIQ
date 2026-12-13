"""Gouverneur mémoire expérimental du spike S2 (architecture v2.0, §6.6).

Les réservations sont faites dans le processus superviseur. Elles représentent les
estimations déclarées par les modules, pas une mesure du RSS réel.
"""

from __future__ import annotations

import threading
import time
from typing import Self


class ResourceLease:
    """Réservation mémoire et, si nécessaire, un créneau d'exécution lourde."""

    def __init__(self, governor: ResourceGovernor, estimated_bytes: int, heavy: bool) -> None:
        self._governor = governor
        self.estimated_bytes = estimated_bytes
        self.heavy = heavy
        self._released = False

    def release(self) -> None:
        """Libère la réservation une seule fois."""
        self._governor._release(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.release()


class ResourceGovernor:
    """Admission atomique selon le budget mémoire et le nombre de tâches lourdes."""

    def __init__(
        self,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
    ) -> None:
        if available_memory_bytes <= 0:
            raise ValueError("available_memory_bytes doit être positif")
        if not 0 < budget_fraction <= 1:
            raise ValueError("budget_fraction doit être dans ]0, 1]")
        if max_heavy < 0:
            raise ValueError("max_heavy ne peut pas être négatif")

        self.available_memory_bytes = available_memory_bytes
        self.budget_bytes = int(available_memory_bytes * budget_fraction)
        self.max_heavy = max_heavy
        self._reserved_bytes = 0
        self._active_heavy = 0
        self._condition = threading.Condition()

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
    ) -> ResourceLease:
        """Attend une capacité disponible puis réserve mémoire et créneau atomiquement.

        Une estimation supérieure au budget est refusée immédiatement : attendre ne
        pourrait jamais rendre cette réservation admissible.
        """
        if estimated_bytes <= 0:
            raise ValueError("estimated_bytes doit être positif")
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while (
                self._reserved_bytes + estimated_bytes > self.budget_bytes
                or (heavy and self._active_heavy >= self.max_heavy)
            ):
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("capacité mémoire indisponible avant le délai")
                self._condition.wait(remaining)

            self._reserved_bytes += estimated_bytes
            if heavy:
                self._active_heavy += 1
            return ResourceLease(self, estimated_bytes, heavy)

    def _release(self, lease: ResourceLease) -> None:
        with self._condition:
            if lease._released:
                return
            lease._released = True
            self._reserved_bytes -= lease.estimated_bytes
            if lease.heavy:
                self._active_heavy -= 1
            self._condition.notify_all()

    def snapshot(self) -> dict[str, int]:
        """Retourne un instantané cohérent des réservations courantes."""
        with self._condition:
            return {
                "available_memory_bytes": self.available_memory_bytes,
                "budget_bytes": self.budget_bytes,
                "reserved_bytes": self._reserved_bytes,
                "remaining_bytes": self.budget_bytes - self._reserved_bytes,
                "active_heavy": self._active_heavy,
                "max_heavy": self.max_heavy,
            }
