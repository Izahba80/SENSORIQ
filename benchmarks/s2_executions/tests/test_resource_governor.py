# ruff: noqa: S101, I001  (assert idiomatique ; import du banc isolé)
"""Tests du budget global et du plafond d'exécutions lourdes."""

import multiprocessing
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from benchmarks.s2_executions import resource_governor
from benchmarks.s2_executions.resource_governor import ResourceGovernor, SQLiteResourceGovernor


def _hold_sqlite_lease(database: str, ready: Any, release: Any) -> None:
    governor = SQLiteResourceGovernor(database, 10_000)
    lease = governor.acquire(1_000, heavy=True, timeout=5)
    ready.set()
    release.wait(5)
    lease.release()


def _crash_with_sqlite_lease(database: str, ready: Any) -> None:
    governor = SQLiteResourceGovernor(database, 10_000)
    governor.acquire(1_000, heavy=True, timeout=5, owner_id="worker-crashed")
    ready.set()
    os._exit(0)


def test_budget_is_frozen_from_startup_available_memory() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)

    state = governor.snapshot()

    assert state["budget_bytes"] == 6_000
    assert state["reserved_bytes"] == 0
    assert state["remaining_bytes"] == 6_000


def test_memory_reservations_cannot_exceed_global_budget() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)
    first = governor.acquire(4_000)

    with pytest.raises(TimeoutError):
        governor.acquire(2_001, timeout=0)

    assert governor.snapshot()["reserved_bytes"] == 4_000
    first.release()
    assert governor.snapshot()["remaining_bytes"] == 6_000


def test_estimate_larger_than_budget_is_rejected_immediately() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)

    with pytest.raises(ValueError, match="supérieure au budget"):
        governor.acquire(6_001)


def test_heavy_admission_is_limited_to_two_and_resumes_after_release() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)
    first = governor.acquire(1_000, heavy=True)
    second = governor.acquire(1_000, heavy=True)
    entered = threading.Event()
    finished = threading.Event()

    def third_heavy() -> None:
        with governor.acquire(1_000, heavy=True, timeout=2):
            entered.set()
            finished.wait(2)

    thread = threading.Thread(target=third_heavy)
    thread.start()
    try:
        assert not entered.wait(0.05)
        assert governor.snapshot()["active_heavy"] == 2
        first.release()
        assert entered.wait(1)
        assert governor.snapshot()["active_heavy"] == 2
    finally:
        finished.set()
        second.release()
        first.release()
        thread.join(timeout=2)

    assert not thread.is_alive()
    assert governor.snapshot()["active_heavy"] == 0
    assert governor.snapshot()["reserved_bytes"] == 0


def test_resource_lease_accounting_attributes_are_read_only() -> None:
    governor = ResourceGovernor(10_000)
    lease = governor.acquire(1_000, heavy=True)

    with pytest.raises(AttributeError):
        lease.estimated_bytes = 5_000  # type: ignore[misc]
    with pytest.raises(AttributeError):
        lease.heavy = False  # type: ignore[misc]

    assert lease.estimated_bytes == 1_000
    assert lease.heavy is True
    lease.release()
    assert governor.snapshot()["reserved_bytes"] == 0
    assert governor.snapshot()["active_heavy"] == 0


def test_release_is_idempotent_and_context_manager_releases() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)

    with governor.acquire(2_000, heavy=True) as lease:
        assert governor.snapshot()["reserved_bytes"] == 2_000
        lease.release()
        lease.release()

    state = governor.snapshot()
    assert state["reserved_bytes"] == 0
    assert state["active_heavy"] == 0


@pytest.mark.parametrize(
    ("available", "fraction", "max_heavy"),
    [
        (0, 0.6, 2),
        (100, 0, 2),
        (100, 1.1, 2),
        (100, 0.6, -1),
    ],
)
def test_invalid_governor_configuration_is_rejected(
    available: int, fraction: float, max_heavy: int
) -> None:
    with pytest.raises(ValueError, match=r".+"):
        ResourceGovernor(
            available_memory_bytes=available,
            budget_fraction=fraction,
            max_heavy=max_heavy,
        )


def test_sqlite_governor_shares_heavy_limit_between_independent_clients(tmp_path: Path) -> None:
    database = tmp_path / "governor.db"
    first_client = SQLiteResourceGovernor(database, 10_000)
    second_client = SQLiteResourceGovernor(database, 10_000)
    first = first_client.acquire(1_000, heavy=True)
    second = second_client.acquire(1_000, heavy=True)
    entered = threading.Event()
    release_third = threading.Event()

    def third_client() -> None:
        with SQLiteResourceGovernor(database, 10_000).acquire(1_000, heavy=True, timeout=2):
            entered.set()
            release_third.wait(2)

    thread = threading.Thread(target=third_client)
    thread.start()
    try:
        assert not entered.wait(0.1)
        assert first_client.snapshot()["active_heavy"] == 2
        first.release()
        assert entered.wait(1)
        assert second_client.snapshot()["active_heavy"] == 2
    finally:
        release_third.set()
        thread.join(timeout=2)
        first.release()
        second.release()

    assert not thread.is_alive()
    assert first_client.snapshot()["reserved_bytes"] == 0


def test_sqlite_governor_enforces_memory_budget_across_clients(tmp_path) -> None:
    database = tmp_path / "budget.db"
    first_client = SQLiteResourceGovernor(database, 10_000)
    second_client = SQLiteResourceGovernor(database, 10_000)
    first = first_client.acquire(4_000)

    with pytest.raises(TimeoutError):
        second_client.acquire(2_001, timeout=0)

    assert second_client.snapshot()["reserved_bytes"] == 4_000
    first.release()
    assert second_client.snapshot()["remaining_bytes"] == 6_000


@pytest.mark.parametrize("governor_kind", ["memory", "sqlite"])
def test_available_capacity_is_admitted_without_wait_when_timeout_is_zero(
    governor_kind: str, tmp_path: Path
) -> None:
    governor = (
        ResourceGovernor(10_000)
        if governor_kind == "memory"
        else SQLiteResourceGovernor(tmp_path / "zero-timeout.db", 10_000)
    )

    with governor.acquire(1_000, timeout=0):
        assert governor.snapshot()["reserved_bytes"] == 1_000

    assert governor.snapshot()["reserved_bytes"] == 0


def test_memory_admission_does_not_admit_after_deadline_when_capacity_is_released(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    governor = ResourceGovernor(10_000, poll_interval=1.0)
    held = governor.acquire(6_000)
    now = 100.0

    def monotonic() -> float:
        return now

    def expire_wait(wait_timeout: float | None = None) -> bool:
        nonlocal now
        assert wait_timeout == pytest.approx(0.05)
        now += wait_timeout
        held.release()
        return True

    monkeypatch.setattr(resource_governor.time, "monotonic", monotonic)
    monkeypatch.setattr(governor._condition, "wait", expire_wait)

    with pytest.raises(TimeoutError, match="avant le délai"):
        governor.acquire(1, timeout=0.05)

    assert governor.snapshot()["reserved_bytes"] == 0


def test_memory_admission_without_deadline_or_cancellation_waits_for_notification(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    governor = ResourceGovernor(10_000, poll_interval=0.01)
    held = governor.acquire(6_000)
    wait_timeouts: list[float | None] = []

    def wake_on_release(wait_timeout: float | None = None) -> bool:
        wait_timeouts.append(wait_timeout)
        held.release()
        return True

    monkeypatch.setattr(governor._condition, "wait", wake_on_release)
    lease = governor.acquire(1)

    assert wait_timeouts == [None]
    assert governor.snapshot()["reserved_bytes"] == 1
    lease.release()


def test_sqlite_governor_shares_reservations_across_processes(tmp_path: Path) -> None:
    database = tmp_path / "process-shared.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    first = governor.acquire(1_000, heavy=True)
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release_child = context.Event()
    process = context.Process(
        target=_hold_sqlite_lease,
        args=(str(database), ready, release_child),
    )
    process.start()
    try:
        assert ready.wait(5)
        with pytest.raises(TimeoutError):
            governor.acquire(1_000, heavy=True, timeout=0.1)
        first.release()
        third = governor.acquire(1_000, heavy=True, timeout=2)
        third.release()
    finally:
        release_child.set()
        first.release()
        process.join(timeout=5)
        if process.is_alive():
            process.terminate()
            process.join(timeout=5)

    assert process.exitcode == 0
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_governor_rejects_inconsistent_client_configuration(tmp_path: Path) -> None:
    database = tmp_path / "config.db"
    SQLiteResourceGovernor(database, 10_000)

    with pytest.raises(ValueError, match="configuration"):
        SQLiteResourceGovernor(database, 20_000)


def test_memory_admission_scenario_reports_third_request_waiting(tmp_path: Path) -> None:
    from benchmarks.s2_executions.scenarios import QUICK, Run, memory_admission

    result = memory_admission(Run(tmp_path, QUICK))

    assert result["third_blocked_while_two_heavy_active"] is True
    assert result["third_admitted_after_first_release"] is True, result
    assert result["active_heavy_after_admission"] == 2
    assert result["thread_finished"] is True
    assert result["reservations_after_cleanup"] == 0
    assert result["heavy_after_cleanup"] == 0


def test_release_owner_only_releases_that_workers_reservations(tmp_path: Path) -> None:
    database = tmp_path / "owners.db"
    # 6 500 octets doivent tenir dans le budget (60 % de 12 000).
    governor = SQLiteResourceGovernor(database, 12_000)
    governor.acquire(1_000, heavy=True, owner_id="worker-a")
    governor.acquire(2_000, owner_id="worker-a")
    governor.acquire(3_000, heavy=True, owner_id="worker-b")
    governor.acquire(500, owner_id=None)

    assert governor.release_owner("worker-a") == 2
    state = governor.snapshot()
    assert state["reserved_bytes"] == 3_500
    assert state["active_heavy"] == 1
    assert governor.release_owner("worker-a") == 0


@pytest.mark.parametrize("owner_id", ["", 17, b"worker"])
def test_sqlite_acquire_rejects_invalid_owner_id(tmp_path: Path, owner_id: object) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "invalid-owner.db", 10_000)

    with pytest.raises(ValueError, match="owner_id"):
        governor.acquire(1_000, owner_id=owner_id)  # type: ignore[arg-type]

    assert governor.snapshot()["reserved_bytes"] == 0


@pytest.mark.parametrize("owner_id", ["", None, 17])
def test_sqlite_release_owner_rejects_invalid_owner_id(tmp_path: Path, owner_id: object) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "invalid-release-owner.db", 10_000)

    with pytest.raises(ValueError, match="owner_id"):
        governor.release_owner(owner_id)  # type: ignore[arg-type]

    assert governor.snapshot()["reserved_bytes"] == 0


def test_release_owner_recovers_lease_after_confirmed_process_death(tmp_path: Path) -> None:
    database = tmp_path / "crashed-owner.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    process = context.Process(
        target=_crash_with_sqlite_lease,
        args=(str(database), ready),
    )
    process.start()
    try:
        assert ready.wait(10), "le worker n'a pas acquis sa réservation à temps"
        process.join(timeout=10)

        assert not process.is_alive(), "le worker n'a pas terminé après son arrêt brutal"
        assert process.exitcode == 0
        assert governor.snapshot()["reserved_bytes"] == 1_000
    finally:
        # Un worker encore vivant ne doit jamais être considéré comme un propriétaire mort.
        if process.is_alive():
            process.terminate()
            process.join(timeout=3)
        if process.is_alive():
            process.kill()
            process.join(timeout=3)

    assert not process.is_alive(), "impossible d'arrêter le worker de test"
    # La purge n'est permise qu'après confirmation effective de la mort du processus.
    assert governor.release_owner("worker-crashed") == 1
    assert governor.snapshot()["reserved_bytes"] == 0
    process.close()


def test_in_process_governor_admits_zero_byte_leases_and_counts_heavy_slots() -> None:
    governor = ResourceGovernor(10_000, max_heavy=2)
    first = governor.acquire(0, heavy=True)
    second = governor.acquire(0, heavy=True)

    assert governor.snapshot()["reserved_bytes"] == 0
    assert governor.snapshot()["active_heavy"] == 2
    with pytest.raises(TimeoutError):
        governor.acquire(0, heavy=True, timeout=0)

    first.release()
    with governor.acquire(0, heavy=True, timeout=1):
        assert governor.snapshot()["active_heavy"] == 2
    second.release()
    assert governor.snapshot()["active_heavy"] == 0


def test_sqlite_governor_admits_zero_byte_leases_and_counts_heavy_slots(
    tmp_path: Path,
) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "zero.db", 10_000, max_heavy=2)
    first = governor.acquire(0, heavy=True)
    second = governor.acquire(0, heavy=True)

    assert governor.snapshot()["reserved_bytes"] == 0
    assert governor.snapshot()["active_heavy"] == 2
    with pytest.raises(TimeoutError):
        governor.acquire(0, heavy=True, timeout=0)

    first.release()
    with governor.acquire(0, heavy=True, timeout=1):
        assert governor.snapshot()["active_heavy"] == 2
    second.release()
    assert governor.snapshot()["active_heavy"] == 0


@pytest.mark.parametrize("governor_kind", ["memory", "sqlite"])
def test_waiting_admission_can_be_cancelled(governor_kind: str, tmp_path: Path) -> None:
    from benchmarks.s2_executions.resource_governor import AdmissionCancelledError

    database = tmp_path / "cancel.db"
    governor = (
        ResourceGovernor(10_000, max_heavy=1, poll_interval=0.01)
        if governor_kind == "memory"
        else SQLiteResourceGovernor(database, 10_000, max_heavy=1, poll_interval=0.01)
    )
    held = governor.acquire(0, heavy=True)
    cancel = threading.Event()
    waiting = threading.Event()
    cancel_checks = 0
    outcome: list[BaseException] = []

    def is_cancelled() -> bool:
        nonlocal cancel_checks
        cancel_checks += 1
        # Le deuxième contrôle prouve que la première tentative a rencontré
        # la capacité occupée avant que le test ne demande l'annulation.
        if cancel_checks >= 2:
            waiting.set()
        return cancel.is_set()

    def wait_for_admission() -> None:
        try:
            governor.acquire(0, heavy=True, cancelled=is_cancelled)
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=wait_for_admission)
    thread.start()
    try:
        assert waiting.wait(1), "la demande n'a pas atteint son cycle d'attente"
        cancel.set()
        thread.join(timeout=1)
    finally:
        held.release()
        thread.join(timeout=1)

    assert not thread.is_alive()
    assert len(outcome) == 1
    assert isinstance(outcome[0], AdmissionCancelledError)


def test_sqlite_preserves_operational_error_from_cancellation_callback(tmp_path: Path) -> None:
    import sqlite3

    governor = SQLiteResourceGovernor(tmp_path / "callback-error.db", 10_000)
    checks = 0

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        if checks == 2:
            raise sqlite3.OperationalError("database is locked in cancellation callback")
        return False

    with pytest.raises(
        sqlite3.OperationalError, match="database is locked in cancellation callback"
    ):
        governor.acquire(1_000, cancelled=cancelled)

    assert checks == 2
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_preserves_database_error_when_cancellation_is_requested(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    governor = SQLiteResourceGovernor(tmp_path / "database-error.db", 10_000)
    original_connect = governor._connect
    checks = 0

    class FailingConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            if statement.startswith("SELECT COALESCE(SUM(estimated_bytes)"):
                raise sqlite3.OperationalError("disk I/O error")
            return self._connection.execute(statement, parameters)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> FailingConnection:
        return FailingConnection(original_connect(timeout=timeout))

    def cancelled() -> bool:
        nonlocal checks
        checks += 1
        return checks == 2

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
        governor.acquire(1_000, cancelled=cancelled)

    assert checks == 1
    monkeypatch.setattr(governor, "_connect", original_connect)
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_busy_lock_wait_is_bounded_by_admission_timeout(tmp_path: Path) -> None:
    import sqlite3
    import time

    database = tmp_path / "locked.db"
    governor = SQLiteResourceGovernor(database, 10_000, poll_interval=0.02)
    lock = sqlite3.connect(database, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    try:
        with pytest.raises(TimeoutError, match="verrou SQLite"):
            governor.acquire(0, timeout=0.15)
    finally:
        lock.execute("ROLLBACK")
        lock.close()

    assert time.monotonic() - started < 0.8


def test_sqlite_busy_lock_wait_is_interruptible(tmp_path: Path) -> None:
    import sqlite3
    import time

    from benchmarks.s2_executions.resource_governor import AdmissionCancelledError

    database = tmp_path / "locked-cancel.db"
    governor = SQLiteResourceGovernor(database, 10_000, poll_interval=0.01)
    lock = sqlite3.connect(database, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    cancel = threading.Event()
    outcome: list[BaseException] = []

    def wait_for_lock() -> None:
        try:
            governor.acquire(0, cancelled=cancel.is_set)
        except BaseException as error:
            outcome.append(error)

    thread = threading.Thread(target=wait_for_lock)
    thread.start()
    try:
        time.sleep(0.06)
        cancel.set()
        thread.join(timeout=1)
    finally:
        lock.execute("ROLLBACK")
        lock.close()
        thread.join(timeout=1)

    assert not thread.is_alive()
    assert len(outcome) == 1
    assert isinstance(outcome[0], AdmissionCancelledError)


def test_sqlite_lock_error_observes_cancellation_without_sampling_twice(
    tmp_path: Path,
) -> None:
    import sqlite3

    from benchmarks.s2_executions.resource_governor import AdmissionCancelledError

    database = tmp_path / "locked-cancel-once.db"
    governor = SQLiteResourceGovernor(database, 10_000, poll_interval=0.01)
    lock = sqlite3.connect(database, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    cancellation_checks = 0

    def cancel_on_second_check() -> bool:
        nonlocal cancellation_checks
        cancellation_checks += 1
        return cancellation_checks == 2

    try:
        with pytest.raises(AdmissionCancelledError):
            governor.acquire(0, timeout=0, cancelled=cancel_on_second_check)
    finally:
        lock.execute("ROLLBACK")
        lock.close()

    assert cancellation_checks == 2


def test_sqlite_migration_preserves_existing_reservations_and_allows_zero(
    tmp_path: Path,
) -> None:
    import sqlite3

    database = tmp_path / "legacy-reservations.db"
    legacy = sqlite3.connect(database)
    legacy.execute(
        """
        CREATE TABLE resource_reservation (
            lease_id TEXT PRIMARY KEY,
            estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0),
            heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
            owner_id TEXT
        )
        """
    )
    legacy.execute(
        "INSERT INTO resource_reservation VALUES ('existing-lease', 1234, 1, 'worker-old')"
    )
    legacy.commit()
    legacy.close()

    governor = SQLiteResourceGovernor(database, 10_000)
    state = governor.snapshot()
    assert state["reserved_bytes"] == 1234
    assert state["active_heavy"] == 1

    conn = sqlite3.connect(database)
    try:
        conn.execute("INSERT INTO resource_reservation VALUES ('zero-lease', 0, 1, 'worker-new')")
        conn.commit()
        rows = conn.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id "
            "FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
    finally:
        conn.close()

    assert rows == [
        ("existing-lease", 1234, 1, "worker-old"),
        ("zero-lease", 0, 1, "worker-new"),
    ]


@pytest.mark.parametrize("estimated_bytes", [-1, True, 1.5])
def test_governors_reject_invalid_memory_estimates(estimated_bytes: object, tmp_path: Path) -> None:
    sqlite_governor = SQLiteResourceGovernor(tmp_path / "invalid.db", 10_000)
    for governor in (ResourceGovernor(10_000), sqlite_governor):
        with pytest.raises(ValueError, match="estimated_bytes"):
            governor.acquire(estimated_bytes)  # type: ignore[arg-type]


def test_governors_reject_non_boolean_heavy_flag(tmp_path: Path) -> None:
    sqlite_governor = SQLiteResourceGovernor(tmp_path / "heavy-type.db", 10_000)
    for governor in (ResourceGovernor(10_000), sqlite_governor):
        with pytest.raises(ValueError, match="heavy"):
            governor.acquire(0, heavy=1)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "constraint",
    [
        "CHECK(estimated_bytes>0)",
        "CHECK ( estimated_bytes  >  0 )",
        'CHECK (("estimated_bytes" > 0))',
        "CHECK ((`estimated_bytes` > 0))",
        "CHECK (([estimated_bytes] > 0))",
    ],
)
def test_sqlite_migration_detects_legacy_constraint_spacing_and_quoting(
    tmp_path: Path, constraint: str
) -> None:
    import sqlite3

    database = tmp_path / "legacy-variant.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        f"estimated_bytes INTEGER NOT NULL {constraint}, "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('legacy', 123, 0, 'worker-old')")
    conn.commit()
    conn.close()

    governor = SQLiteResourceGovernor(database, 10_000)
    assert governor.snapshot()["reserved_bytes"] == 123
    conn = sqlite3.connect(database)
    try:
        conn.execute("INSERT INTO resource_reservation VALUES ('zero', 0, 0, 'worker-new')")
        conn.commit()
    finally:
        conn.close()


def test_sqlite_migration_rejects_extra_columns_without_data_loss(tmp_path: Path) -> None:
    import sqlite3

    database = tmp_path / "legacy-extra-column.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT, diagnostic TEXT)"
    )
    conn.execute(
        "INSERT INTO resource_reservation VALUES ('keep-me', 456, 1, 'worker', 'metadata')"
    )
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    conn.close()

    with pytest.raises(RuntimeError, match="schéma de colonnes non pris en charge"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()
    assert after_sql == before_sql
    assert rows == [("keep-me", 456, 1, "worker", "metadata")]


@pytest.mark.parametrize("object_kind", ["index", "trigger", "unique"])
def test_sqlite_migration_rejects_custom_schema_objects_without_data_loss(
    tmp_path: Path, object_kind: str
) -> None:
    import sqlite3

    database = tmp_path / f"legacy-{object_kind}.db"
    conn = sqlite3.connect(database)
    owner_column = "owner_id TEXT UNIQUE" if object_kind == "unique" else "owner_id TEXT"
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        f"{owner_column})"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 789, 1, 'worker')")
    if object_kind == "index":
        conn.execute("CREATE INDEX custom_reservation_owner ON resource_reservation(owner_id)")
    elif object_kind == "trigger":
        conn.execute(
            "CREATE TRIGGER custom_reservation_guard "
            "BEFORE INSERT ON resource_reservation "
            "BEGIN SELECT RAISE(ABORT, 'guard'); END"
        )
    conn.commit()
    before = conn.execute(
        "SELECT type, name, sql FROM sqlite_master "
        "WHERE tbl_name='resource_reservation' ORDER BY type, name"
    ).fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="index, contrainte UNIQUE ou trigger personnalisé"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after = conn.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE tbl_name='resource_reservation' ORDER BY type, name"
        ).fetchall()
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()
    assert after == before
    assert rows == [("keep-me", 789, 1, "worker")]


def test_sqlite_migration_rejects_custom_check_constraint_without_data_loss(
    tmp_path: Path,
) -> None:
    import sqlite3

    database = tmp_path / "legacy-custom-check.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY CHECK (lease_id <> ''), "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 321, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    conn.close()

    with pytest.raises(RuntimeError, match="contrainte CHECK personnalisée"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql
    assert rows == [("keep-me", 321, 1, "worker")]


def test_sqlite_migration_rejects_column_default_without_data_loss(tmp_path: Path) -> None:
    import sqlite3

    database = tmp_path / "legacy-default.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT DEFAULT 'legacy-worker')"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    conn.close()

    with pytest.raises(RuntimeError, match="valeur par défaut"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql
    assert rows == [("keep-me", 654, 1, "worker")]


@pytest.mark.parametrize("cancel_point", ["before_commit", "after_commit"])
def test_sqlite_admission_cancellation_respects_commit_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cancel_point: str
) -> None:
    """Before COMMIT cancellation rolls back; after COMMIT the caller owns the lease."""
    import sqlite3

    from benchmarks.s2_executions.resource_governor import AdmissionCancelledError

    database = tmp_path / f"cancel-{cancel_point}.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    cancelled = threading.Event()
    original_connect = governor._connect

    class CancellationConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            cursor = self._connection.execute(statement, parameters)
            normalized = statement.strip().upper()
            if (
                cancel_point == "before_commit"
                and normalized.startswith("INSERT INTO RESOURCE_RESERVATION")
            ) or (cancel_point == "after_commit" and normalized == "COMMIT"):
                cancelled.set()
            return cursor

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> CancellationConnection:
        return CancellationConnection(original_connect(timeout=timeout))

    monkeypatch.setattr(governor, "_connect", connect)

    if cancel_point == "before_commit":
        with pytest.raises(AdmissionCancelledError):
            governor.acquire(1_000, heavy=True, cancelled=cancelled.is_set)
        state = governor.snapshot()
        assert state["reserved_bytes"] == 0
        assert state["active_heavy"] == 0
        return

    lease = governor.acquire(1_000, heavy=True, cancelled=cancelled.is_set)
    state = governor.snapshot()
    assert cancelled.is_set()
    assert state["reserved_bytes"] == 1_000
    assert state["active_heavy"] == 1

    lease.release()
    final_state = governor.snapshot()
    assert final_state["reserved_bytes"] == 0
    assert final_state["active_heavy"] == 0


def test_sqlite_release_is_bounded_and_can_be_retried_after_lock(tmp_path: Path) -> None:
    import sqlite3
    import time

    database = tmp_path / "release-lock.db"
    governor = SQLiteResourceGovernor(database, 10_000, poll_interval=0.02)
    lease = governor.acquire(1_000)
    lock = sqlite3.connect(database, isolation_level=None)
    lock.execute("BEGIN IMMEDIATE")
    started = time.monotonic()
    try:
        with pytest.raises(sqlite3.OperationalError):
            lease.release()
        assert time.monotonic() - started < 0.5
        assert lease._released is False
    finally:
        lock.execute("ROLLBACK")
        lock.close()

    lease.release()
    assert lease._released is True
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_release_after_owner_cleanup_is_idempotent(tmp_path: Path) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "owner-release.db", 10_000)
    lease = governor.acquire(1_000, owner_id="worker-cleaned")

    assert governor.release_owner("worker-cleaned") == 1
    lease.release()

    assert lease._released is True
    assert governor.snapshot()["reserved_bytes"] == 0


def test_context_manager_preserves_body_exception_when_release_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    governor = ResourceGovernor(10_000)
    lease = governor.acquire(1_000)

    def fail_release(_lease: object) -> None:
        raise RuntimeError("release failed")

    monkeypatch.setattr(governor, "_release", fail_release)

    with pytest.raises(ValueError, match="body failed") as captured, lease:
        raise ValueError("body failed")

    assert any("release failed" in note for note in getattr(captured.value, "__notes__", []))
    assert lease._released is False


def test_context_manager_propagates_release_error_without_body_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    governor = ResourceGovernor(10_000)
    lease = governor.acquire(1_000)

    def fail_release(_lease: object) -> None:
        raise RuntimeError("release failed")

    monkeypatch.setattr(governor, "_release", fail_release)

    with pytest.raises(RuntimeError, match="release failed"), lease:
        pass

    assert lease._released is False


def test_sqlite_cleans_reservation_when_commit_acknowledgement_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A committed reservation is removed if COMMIT reports an ambiguous failure."""
    import sqlite3

    database = tmp_path / "ambiguous-commit.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect

    class LostCommitAcknowledgement:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            cursor = self._connection.execute(statement, parameters)
            if statement.strip().upper() == "COMMIT":
                raise sqlite3.OperationalError("commit acknowledgement lost")
            return cursor

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> LostCommitAcknowledgement:
        return LostCommitAcknowledgement(original_connect(timeout=timeout))

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="commit acknowledgement lost"):
        governor.acquire(1_000, owner_id="worker-ambiguous")

    assert governor.snapshot()["reserved_bytes"] == 0
    assert governor.release_owner("worker-ambiguous") == 0


def test_sqlite_failed_post_commit_cleanup_preserves_error_and_owner_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed emergency DELETE is reported and remains recoverable by owner."""
    import sqlite3

    database = tmp_path / "failed-emergency-cleanup.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    original_connect = governor._connect
    now = 100.0
    connect_calls = 0

    def monotonic() -> float:
        return now

    class AdmissionConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            nonlocal now
            cursor = self._connection.execute(statement, parameters)
            if statement.strip().upper() == "COMMIT":
                now = 101.0
            return cursor

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    class FailedCleanupConnection:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def execute(self, statement: str, parameters: tuple = ()) -> Any:
            if statement.strip().upper().startswith("DELETE FROM RESOURCE_RESERVATION"):
                raise sqlite3.OperationalError("emergency cleanup failed")
            return self._connection.execute(statement, parameters)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> Any:
        nonlocal connect_calls
        connect_calls += 1
        connection = original_connect(timeout=timeout)
        if connect_calls == 1:
            return AdmissionConnection(connection)
        if connect_calls == 2:
            return FailedCleanupConnection(connection)
        return connection

    monkeypatch.setattr(resource_governor.time, "monotonic", monotonic)
    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(TimeoutError, match="délai global d'admission SQLite dépassé") as captured:
        governor.acquire(1_000, timeout=1.0, owner_id="worker-needs-recovery")

    assert any(
        "emergency cleanup failed" in note for note in getattr(captured.value, "__notes__", [])
    )
    assert governor.snapshot()["reserved_bytes"] == 1_000
    assert governor.release_owner("worker-needs-recovery") == 1
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_release_remains_retryable_when_connection_close_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    governor = SQLiteResourceGovernor(tmp_path / "release-close-error.db", 10_000)
    lease = governor.acquire(1_000)
    original_connect = governor._connect
    close_calls = 0

    class CloseFailsOnce:
        def __init__(self, connection: sqlite3.Connection) -> None:
            self._connection = connection

        def close(self) -> None:
            nonlocal close_calls
            self._connection.close()
            close_calls += 1
            if close_calls == 1:
                raise sqlite3.OperationalError("connection close failed")

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    def connect(*, timeout: float) -> Any:
        connection = original_connect(timeout=timeout)
        if close_calls == 0:
            return CloseFailsOnce(connection)
        return connection

    monkeypatch.setattr(governor, "_connect", connect)

    with pytest.raises(sqlite3.OperationalError, match="connection close failed"):
        lease.release()

    assert lease._released is False
    assert governor.snapshot()["reserved_bytes"] == 0

    lease.release()

    assert lease._released is True
    assert governor.snapshot()["reserved_bytes"] == 0



def test_sqlite_governor_rejects_configuration_mutated_after_initialization(
    tmp_path: Path,
) -> None:
    database = tmp_path / "mutated-governor-config.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    external = sqlite3.connect(database)
    try:
        external.execute(
            "UPDATE resource_governor_config SET budget_bytes = budget_bytes - 1 "
            "WHERE singleton = 1"
        )
        external.commit()
    finally:
        external.close()

    with pytest.raises(RuntimeError, match="configuration persistée"):
        governor.acquire(100, timeout=0)
    with pytest.raises(RuntimeError, match="configuration persistée"):
        governor.snapshot()


def test_sqlite_release_is_safe_when_two_threads_release_same_lease(
    tmp_path: Path,
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    governor = SQLiteResourceGovernor(tmp_path / "concurrent-release.db", 10_000)
    lease = governor.acquire(1_000)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(lease.release) for _ in range(2)]
        for future in futures:
            future.result(timeout=5)
    assert governor.snapshot()["reserved_bytes"] == 0  # noqa: S101


def test_sqlite_context_manager_preserves_body_error_when_release_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "context-release-failure.db", 10_000)
    lease = governor.acquire(100)

    def fail_release(_lease: object) -> None:
        raise RuntimeError("injected SQLite release failure")

    monkeypatch.setattr(governor, "_release", fail_release)
    with pytest.raises(ValueError, match="body failure") as captured:
        with lease:
            raise ValueError("body failure")
    assert any(
        "injected SQLite release failure" in note
        for note in getattr(captured.value, "__notes__", [])
    )  # noqa: S101



def test_implicit_owner_ids_are_unique_across_governor_instances(
    tmp_path: Path,
) -> None:
    database = tmp_path / "independent-owner-scopes.db"
    first = SQLiteResourceGovernor(database, 10_000)
    second = SQLiteResourceGovernor(database, 10_000)
    first.acquire(1_000)
    second.acquire(2_000)

    assert first.owner_id != second.owner_id  # noqa: S101
    assert first.release_owner(first.owner_id) == 1  # noqa: S101
    assert second.snapshot()["reserved_bytes"] == 2_000  # noqa: S101
    assert second.release_owner(second.owner_id) == 1  # noqa: S101
    assert second.snapshot()["reserved_bytes"] == 0  # noqa: S101
