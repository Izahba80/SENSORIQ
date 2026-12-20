"""Gouverneur mémoire expérimental du spike S2 (architecture v2.0, §6.6).

Les réservations représentent les estimations déclarées par les modules, pas une mesure du RSS.
Les attentes peuvent être limitées par délai et interrompues par le demandeur.
"""

from __future__ import annotations

import math
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Self

_WAIT_POLL_INTERVAL_S = 0.05


class ResourceAdmissionCancelled(RuntimeError):
    """L'admission a été interrompue par une demande d'annulation."""


def _validate_acquire_arguments(
    estimated_bytes: int,
    heavy: bool,
    timeout: float | None,
) -> None:
    if type(estimated_bytes) is not int or estimated_bytes < 0:
        raise ValueError("estimated_bytes doit être un entier positif ou nul")
    if type(heavy) is not bool:
        raise ValueError("heavy doit être un booléen")
    if timeout is not None and (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout < 0
    ):
        raise ValueError("timeout doit être un nombre fini positif ou nul")


def _check_cancelled(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise ResourceAdmissionCancelled("admission mémoire annulée")


def _is_sqlite_busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    if isinstance(code, int):
        base_code = code & 0xFF
        if base_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return True
    message = str(error).lower()
    return "locked" in message or "busy" in message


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
        if type(available_memory_bytes) is not int or available_memory_bytes <= 0:
            raise ValueError("available_memory_bytes doit être un entier positif")
        if (
            isinstance(budget_fraction, bool)
            or not isinstance(budget_fraction, (int, float))
            or not math.isfinite(budget_fraction)
            or not 0 < budget_fraction <= 1
        ):
            raise ValueError("budget_fraction doit être dans ]0, 1]")
        if type(max_heavy) is not int or max_heavy < 0:
            raise ValueError("max_heavy doit être un entier positif ou nul")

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
        cancel_check: Callable[[], bool] | None = None,
    ) -> ResourceLease:
        """Attend une capacité puis réserve mémoire et créneau atomiquement.

        Une estimation de zéro octet est valide. Le drapeau heavy reste indépendant :
        une tâche lourde de zéro octet réserve toujours un créneau lourd.
        """
        _validate_acquire_arguments(estimated_bytes, heavy, timeout)
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while True:
                _check_cancelled(cancel_check)
                memory_available = self._reserved_bytes + estimated_bytes <= self.budget_bytes
                heavy_available = not heavy or self._active_heavy < self.max_heavy
                if memory_available and heavy_available:
                    self._reserved_bytes += estimated_bytes
                    if heavy:
                        self._active_heavy += 1
                    return ResourceLease(self, estimated_bytes, heavy)

                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("capacité mémoire indisponible avant le délai")
                wait_for = (
                    _WAIT_POLL_INTERVAL_S
                    if remaining is None
                    else min(_WAIT_POLL_INTERVAL_S, remaining)
                )
                self._condition.wait(wait_for)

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

    BEGIN IMMEDIATE sérialise le contrôle du budget et l'insertion de réservation. Les attentes
    de verrou sont courtes et répétées afin de respecter le délai et de vérifier l'annulation.
    """

    def __init__(
        self,
        database_path: str | Path,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
        poll_interval: float = 0.02,
        sqlite_busy_timeout_s: float = 0.25,
    ) -> None:
        super().__init__(
            available_memory_bytes,
            budget_fraction=budget_fraction,
            max_heavy=max_heavy,
        )
        if (
            isinstance(poll_interval, bool)
            or not isinstance(poll_interval, (int, float))
            or not math.isfinite(poll_interval)
            or poll_interval <= 0
        ):
            raise ValueError("poll_interval doit être un nombre fini strictement positif")
        if (
            isinstance(sqlite_busy_timeout_s, bool)
            or not isinstance(sqlite_busy_timeout_s, (int, float))
            or not math.isfinite(sqlite_busy_timeout_s)
            or sqlite_busy_timeout_s < 0
        ):
            raise ValueError("sqlite_busy_timeout_s doit être un nombre fini positif ou nul")

        self.database_path = Path(database_path)
        self.poll_interval = float(poll_interval)
        self.sqlite_busy_timeout_s = float(sqlite_busy_timeout_s)

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            self._ensure_reservation_schema(conn)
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
                raise ValueError("configuration du gouverneur différente de celle du superviseur")
            conn.execute("COMMIT")
        except BaseException:
            if conn.in_transaction:
                with suppress(sqlite3.Error):
                    conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()

    @staticmethod
    def _ensure_reservation_schema(conn: sqlite3.Connection) -> None:
        table = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()
        if table is None:
            conn.execute(
                """
                CREATE TABLE resource_reservation (
                    lease_id TEXT PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
            return

        columns = {row[1] for row in conn.execute("PRAGMA table_info(resource_reservation)")}
        if "owner_id" not in columns:
            conn.execute("ALTER TABLE resource_reservation ADD COLUMN owner_id TEXT")

        schema_sql = str(table[0] or "")
        compact_sql = "".join(schema_sql.lower().split())
        if "check(estimated_bytes>0)" in compact_sql:
            # Migration atomique : conserver toutes les réservations actives en assouplissant
            # uniquement la contrainte qui interdisait les estimations de zéro octet.
            conn.execute("DROP TABLE IF EXISTS resource_reservation_next")
            conn.execute(
                """
                CREATE TABLE resource_reservation_next (
                    lease_id TEXT PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
            conn.execute(
                "INSERT INTO resource_reservation_next "
                "(lease_id, estimated_bytes, heavy, owner_id) "
                "SELECT lease_id, estimated_bytes, heavy, owner_id FROM resource_reservation"
            )
            conn.execute("DROP TABLE resource_reservation")
            conn.execute(
                "ALTER TABLE resource_reservation_next RENAME TO resource_reservation"
            )

    def _connect(self, *, busy_timeout_s: float | None = None) -> sqlite3.Connection:
        timeout = self.sqlite_busy_timeout_s if busy_timeout_s is None else busy_timeout_s
        conn = sqlite3.connect(
            str(self.database_path),
            timeout=timeout,
            isolation_level=None,
        )
        conn.execute(f"PRAGMA busy_timeout={max(0, int(timeout * 1000))}")
        return conn

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        owner_id: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ResourceLease:
        _validate_acquire_arguments(estimated_bytes, heavy, timeout)
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")
        if owner_id is not None and (not isinstance(owner_id, str) or not owner_id.strip()):
            raise ValueError("owner_id doit être une chaîne non vide lorsqu'il est fourni")

        deadline = None if timeout is None else time.monotonic() + timeout
        lease_id = uuid.uuid4().hex
        last_busy_error: sqlite3.OperationalError | None = None

        while True:
            _check_cancelled(cancel_check)
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            busy_timeout = min(self.sqlite_busy_timeout_s, self.poll_interval)
            if remaining is not None:
                busy_timeout = min(busy_timeout, remaining)

            conn = self._connect(busy_timeout_s=busy_timeout)
            try:
                try:
                    conn.execute("BEGIN IMMEDIATE")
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
                except sqlite3.OperationalError as exc:
                    if not _is_sqlite_busy(exc):
                        raise
                    last_busy_error = exc
                    if conn.in_transaction:
                        with suppress(sqlite3.Error):
                            conn.execute("ROLLBACK")
            finally:
                conn.close()

            _check_cancelled(cancel_check)
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                raise TimeoutError("verrou ou capacité SQLite indisponible avant le délai") from (
                    last_busy_error
                )
            wait_for = (
                self.poll_interval if remaining is None else min(self.poll_interval, remaining)
            )
            time.sleep(wait_for)

    def _release(self, lease: ResourceLease) -> None:
        if lease._released:
            return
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
        """Libère les réservations d'un propriétaire après confirmation de sa mort."""
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id doit être une chaîne non vide")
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
