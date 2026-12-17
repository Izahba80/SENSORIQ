"""Gouverneur mémoire expérimental du spike S2 (architecture v2.0, §6.6).

Les réservations sont faites dans le processus superviseur. Elles représentent les
estimations déclarées par les modules, pas une mesure du RSS réel.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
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
        if timeout is not None and timeout < 0:
            raise ValueError("timeout ne peut pas être négatif")
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while self._reserved_bytes + estimated_bytes > self.budget_bytes or (
                heavy and self._active_heavy >= self.max_heavy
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


class SQLiteResourceGovernor(ResourceGovernor):
    """Gouverneur partagé entre processus via réservations transactionnelles SQLite.

    Contrairement au ResourceGovernor en mémoire, chaque client peut être dans un processus
    distinct. La transaction BEGIN IMMEDIATE sérialise le contrôle du budget et l'insertion
    de la réservation : deux workers ne peuvent pas dépasser simultanément le plafond.
    """

    def __init__(
        self,
        database_path: str | Path,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
        poll_interval: float = 0.02,
    ) -> None:
        import sqlite3

        super().__init__(
            available_memory_bytes,
            budget_fraction=budget_fraction,
            max_heavy=max_heavy,
        )
        if poll_interval <= 0:
            raise ValueError("poll_interval doit être strictement positif")
        self.database_path = Path(database_path)
        self.poll_interval = poll_interval
        self._sqlite3 = sqlite3
        conn = self._connect()
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS resource_reservation (
                    lease_id TEXT PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
            reservation_columns = {
                row[1] for row in conn.execute("PRAGMA table_info(resource_reservation)")
            }
            if "owner_id" not in reservation_columns:
                conn.execute("ALTER TABLE resource_reservation ADD COLUMN owner_id TEXT")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS resource_governor_config (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    available_memory_bytes INTEGER NOT NULL,
                    budget_bytes INTEGER NOT NULL,
                    max_heavy INTEGER NOT NULL
                )
                """
            )
            conn.execute("BEGIN IMMEDIATE")
            config = conn.execute(
                "SELECT available_memory_bytes, budget_bytes, max_heavy "
                "FROM resource_governor_config WHERE singleton = 1"
            ).fetchone()
            expected = (self.available_memory_bytes, self.budget_bytes, self.max_heavy)
            if config is None:
                conn.execute(
                    "INSERT INTO resource_governor_config "
                    "(singleton, available_memory_bytes, budget_bytes, max_heavy) "
                    "VALUES (1, ?, ?, ?)",
                    expected,
                )
            elif tuple(config) != expected:
                conn.execute("ROLLBACK")
                raise ValueError("configuration du gouverneur différente de celle du superviseur")
            conn.execute("COMMIT")
        finally:
            conn.close()

    def _connect(self, *, timeout: float = 10.0):
        bounded_timeout = max(0.0, timeout)
        conn = self._sqlite3.connect(
            str(self.database_path), timeout=bounded_timeout, isolation_level=None
        )
        conn.execute(f"PRAGMA busy_timeout={int(bounded_timeout * 1000)}")
        return conn

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        owner_id: str | None = None,
    ) -> ResourceLease:
        import time
        import uuid

        if estimated_bytes <= 0:
            raise ValueError("estimated_bytes doit être positif")
        if timeout is not None and timeout < 0:
            raise ValueError("timeout ne peut pas être négatif")
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        lease_id = uuid.uuid4().hex
        while True:
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            connection_timeout = 10.0 if remaining is None else min(10.0, remaining)
            conn = self._connect(timeout=connection_timeout)
            lock_error = None
            try:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                except self._sqlite3.OperationalError as error:
                    if "locked" not in str(error).lower():
                        raise
                    lock_error = error
                if lock_error is None:
                    reserved, active_heavy = conn.execute(
                        "SELECT COALESCE(SUM(estimated_bytes), 0), "
                        "COALESCE(SUM(heavy), 0) FROM resource_reservation"
                    ).fetchone()
                    if reserved + estimated_bytes <= self.budget_bytes and (
                        not heavy or active_heavy < self.max_heavy
                    ):
                        conn.execute(
                            "INSERT INTO resource_reservation "
                            "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
                            (lease_id, estimated_bytes, int(heavy), owner_id),
                        )
                        conn.execute("COMMIT")
                        lease = ResourceLease(self, estimated_bytes, heavy)
                        lease._lease_id = lease_id
                        return lease
                    conn.execute("ROLLBACK")
            finally:
                conn.close()

            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(
                        "capacité mémoire indisponible avant le délai"
                    ) from lock_error
                time.sleep(min(self.poll_interval, remaining))
            else:
                time.sleep(self.poll_interval)

    def _release(self, lease: ResourceLease) -> None:
        lease_id = getattr(lease, "_lease_id", None)
        if lease_id is None:
            return
        conn = self._connect()
        try:
            conn.execute("DELETE FROM resource_reservation WHERE lease_id = ?", (lease_id,))
        finally:
            conn.close()
        lease._released = True

    def release_owner(self, owner_id: str) -> int:
        """Libère toutes les réservations d'un propriétaire après arrêt confirmé du processus.

        Cette méthode ne doit jamais être appelée sur la seule base d'un heartbeat expiré :
        le superviseur doit d'abord avoir confirmé que le processus propriétaire est mort.
        """
        if not owner_id:
            raise ValueError("owner_id doit être non vide")
        conn = self._connect()
        try:
            cursor = conn.execute(
                "DELETE FROM resource_reservation WHERE owner_id = ?", (owner_id,)
            )
            return cursor.rowcount
        finally:
            conn.close()

    def snapshot(self) -> dict[str, int]:
        conn = self._connect()
        try:
            reserved, active_heavy = conn.execute(
                "SELECT COALESCE(SUM(estimated_bytes), 0), "
                "COALESCE(SUM(heavy), 0) FROM resource_reservation"
            ).fetchone()
        finally:
            conn.close()
        return {
            "available_memory_bytes": self.available_memory_bytes,
            "budget_bytes": self.budget_bytes,
            "reserved_bytes": reserved,
            "remaining_bytes": self.budget_bytes - reserved,
            "active_heavy": active_heavy,
            "max_heavy": self.max_heavy,
        }
