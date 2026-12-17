"""Façade de soumission avec estimation et précontrôle du budget mémoire."""

from __future__ import annotations

import sqlite3
from typing import Any

from benchmarks.s2_executions import store
from benchmarks.s2_executions.tasks import estimate_task


class SubmissionRejectedError(ValueError):
    """La tâche dépasse le budget mémoire maximal autorisé à la soumission."""


class SubmissionService:
    """Estime chaque tâche avant de la persister dans la file d'exécutions.

    Le budget est fourni par la racine de composition et reste identique pour toutes
    les soumissions d'un même run. Cette façade effectue un précontrôle individuel ;
    le ResourceGovernor arbitrera la somme des réservations au démarrage des workers.
    """

    def __init__(self, conn: sqlite3.Connection, budget_bytes: int) -> None:
        if type(budget_bytes) is not int or budget_bytes <= 0:
            raise ValueError("budget_bytes doit être un entier strictement positif")
        self._conn = conn
        self._budget_bytes = budget_bytes

    def submit(
        self,
        kind: str,
        params: dict[str, Any] | None = None,
        *,
        priority: int = 0,
        now: float | None = None,
    ) -> str:
        """Estime, refuse si nécessaire, puis ajoute la tâche en file."""
        normalized_params = {} if params is None else params
        estimate = estimate_task(kind, normalized_params)
        if estimate.estimated_bytes > self._budget_bytes:
            raise SubmissionRejectedError(
                "submission.memory_budget_exceeded: "
                f"{estimate.estimated_bytes} octets estimés pour "
                f"{self._budget_bytes} octets autorisés"
            )
        return store.enqueue(
            self._conn,
            kind,
            normalized_params,
            priority=priority,
            now=now,
            estimated_bytes=estimate.estimated_bytes,
            heavy=estimate.heavy,
        )
