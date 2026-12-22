# ruff: noqa: S101, I001  (assert idiomatique ; import du banc isolé)
"""Tests du budget global et du plafond d'exécutions lourdes."""

import multiprocessing
import os
import threading
from pathlib import Path
from typing import Any

import pytest

from benchmarks.s2_executions.resource_governor import (
    ResourceAdmissionCancelledError,
    ResourceGovernor,
    SQLiteResourceGovernor,
)


def _hold_sqlite_lease(database: str, ready: Any, release: Any) -> None:
    governor = SQLiteResourceGovernor(database, 10_000)
    lease = governor.acquire(1_000, heavy=True, timeout=5, owner_id="worker-child")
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
    first = first_client.acquire(1_000, heavy=True, owner_id="worker-a")
    second = second_client.acquire(1_000, heavy=True, owner_id="worker-b")
    entered = threading.Event()
    release_third = threading.Event()

    def third_client() -> None:
        with SQLiteResourceGovernor(database, 10_000).acquire(
            1_000, heavy=True, timeout=2, owner_id="worker-c"
        ):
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
        first.release()
        second.release()
        thread.join(timeout=2)

    assert not thread.is_alive()
    assert first_client.snapshot()["reserved_bytes"] == 0


def test_sqlite_governor_enforces_memory_budget_across_clients(tmp_path) -> None:
    database = tmp_path / "budget.db"
    first_client = SQLiteResourceGovernor(database, 10_000)
    second_client = SQLiteResourceGovernor(database, 10_000)
    first = first_client.acquire(4_000, owner_id="worker-a")

    with pytest.raises(TimeoutError):
        second_client.acquire(2_001, timeout=0, owner_id="worker-b")

    assert second_client.snapshot()["reserved_bytes"] == 4_000
    first.release()
    assert second_client.snapshot()["remaining_bytes"] == 6_000


def test_sqlite_governor_shares_reservations_across_processes(tmp_path: Path) -> None:
    database = tmp_path / "process-shared.db"
    governor = SQLiteResourceGovernor(database, 10_000)
    first = governor.acquire(1_000, heavy=True, owner_id="worker-main")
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
            governor.acquire(1_000, heavy=True, timeout=0.1, owner_id="worker-waiter")
        first.release()
        third = governor.acquire(1_000, heavy=True, timeout=2, owner_id="worker-replacement")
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
    assert result["third_admitted_after_first_release"] is True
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
    with pytest.raises(ValueError, match="owner_id"):
        governor.acquire(500, owner_id=None)

    assert governor.release_owner("worker-a") == 2
    state = governor.snapshot()
    assert state["reserved_bytes"] == 3_000
    assert state["active_heavy"] == 1
    assert governor.release_owner("worker-a") == 0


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


def test_zero_byte_reservations_are_admitted_and_released(
    tmp_path: Path,
) -> None:
    memory_governor = ResourceGovernor(available_memory_bytes=10_000)
    memory_lease = memory_governor.acquire(0)
    assert memory_governor.snapshot()["reserved_bytes"] == 0
    memory_lease.release()
    assert memory_governor.snapshot()["reserved_bytes"] == 0

    sqlite_governor = SQLiteResourceGovernor(tmp_path / "zero.db", 10_000)
    sqlite_lease = sqlite_governor.acquire(0, owner_id="zero-worker")
    assert sqlite_governor.snapshot()["reserved_bytes"] == 0
    sqlite_lease.release()
    assert sqlite_governor.snapshot()["reserved_bytes"] == 0


def test_zero_byte_heavy_lease_still_reserves_a_heavy_slot(
    tmp_path: Path,
) -> None:
    memory_governor = ResourceGovernor(available_memory_bytes=10_000, max_heavy=1)
    memory_lease = memory_governor.acquire(0, heavy=True)
    with pytest.raises(TimeoutError):
        memory_governor.acquire(0, heavy=True, timeout=0)
    memory_lease.release()
    assert memory_governor.snapshot()["active_heavy"] == 0

    sqlite_governor = SQLiteResourceGovernor(tmp_path / "zero-heavy.db", 10_000, max_heavy=1)
    sqlite_lease = sqlite_governor.acquire(0, heavy=True, owner_id="heavy-zero")
    with pytest.raises(TimeoutError):
        sqlite_governor.acquire(0, heavy=True, timeout=0, owner_id="heavy-waiter")
    sqlite_lease.release()
    assert sqlite_governor.snapshot()["active_heavy"] == 0


def test_sqlite_governor_migrates_positive_only_reservation_schema(
    tmp_path: Path,
) -> None:
    import sqlite3

    database = tmp_path / "legacy-reservations.db"
    conn = sqlite3.connect(database)
    try:
        conn.execute(
            """
            CREATE TABLE resource_reservation (
                lease_id TEXT PRIMARY KEY,
                estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0),
                heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                owner_id TEXT
            )
            """
        )
        conn.execute(
            "INSERT INTO resource_reservation "
            "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
            ("legacy-lease", 1_000, 1, "legacy-worker"),
        )
        conn.commit()
    finally:
        conn.close()

    governor = SQLiteResourceGovernor(database, 10_000, max_heavy=2)

    assert governor.snapshot()["reserved_bytes"] == 1_000
    assert governor.snapshot()["active_heavy"] == 1
    zero_lease = governor.acquire(0, owner_id="zero-worker")
    zero_lease.release()
    assert governor.release_owner("legacy-worker") == 1
    assert governor.snapshot()["reserved_bytes"] == 0
    assert governor.snapshot()["active_heavy"] == 0


def test_memory_governor_wait_is_interruptible() -> None:
    governor = ResourceGovernor(available_memory_bytes=10_000)
    held = governor.acquire(6_000)
    cancel_event = threading.Event()
    entered_wait = threading.Event()
    finished = threading.Event()
    errors: list[BaseException] = []

    def cancel_check() -> bool:
        entered_wait.set()
        return cancel_event.is_set()

    def waiter() -> None:
        try:
            governor.acquire(1, cancel_check=cancel_check)
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()

    thread = threading.Thread(target=waiter)
    thread.start()
    try:
        assert entered_wait.wait(1)
        cancel_event.set()
        assert finished.wait(1)
    finally:
        held.release()
        thread.join(timeout=2)

    assert not thread.is_alive()
    assert len(errors) == 1
    assert isinstance(errors[0], ResourceAdmissionCancelledError)
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_governor_wait_is_interruptible_when_capacity_is_unavailable(
    tmp_path: Path,
) -> None:
    governor = SQLiteResourceGovernor(tmp_path / "cancel-capacity.db", 10_000)
    held = governor.acquire(6_000, owner_id="waiting-owner")
    cancel_event = threading.Event()
    entered_wait = threading.Event()
    finished = threading.Event()
    errors: list[BaseException] = []

    def cancel_check() -> bool:
        entered_wait.set()
        return cancel_event.is_set()

    def waiter() -> None:
        try:
            governor.acquire(1, owner_id="cancel-owner", cancel_check=cancel_check)
        except BaseException as exc:
            errors.append(exc)
        finally:
            finished.set()

    thread = threading.Thread(target=waiter)
    thread.start()
    try:
        assert entered_wait.wait(1)
        cancel_event.set()
        assert finished.wait(1)
    finally:
        held.release()
        thread.join(timeout=2)

    assert not thread.is_alive()
    assert len(errors) == 1
    assert isinstance(errors[0], ResourceAdmissionCancelledError)
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_busy_lock_respects_acquire_timeout(tmp_path: Path) -> None:
    import sqlite3
    import time

    database = tmp_path / "busy-timeout.db"
    governor = SQLiteResourceGovernor(
        database,
        10_000,
        poll_interval=0.01,
        sqlite_busy_timeout_s=0.25,
    )
    locker = sqlite3.connect(database, timeout=0, isolation_level=None)
    try:
        locker.execute("BEGIN IMMEDIATE")
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            governor.acquire(1, timeout=0.08, owner_id="busy-owner")
        elapsed = time.monotonic() - started
        assert elapsed < 0.5
    finally:
        if locker.in_transaction:
            locker.execute("ROLLBACK")
        locker.close()


def test_sqlite_busy_lock_is_interruptible(tmp_path: Path) -> None:
    import sqlite3
    import time

    database = tmp_path / "busy-cancel.db"
    governor = SQLiteResourceGovernor(
        database,
        10_000,
        poll_interval=0.01,
        sqlite_busy_timeout_s=0.25,
    )
    locker = sqlite3.connect(database, timeout=0, isolation_level=None)
    cancel_event = threading.Event()
    entered_wait = threading.Event()

    def cancel_check() -> bool:
        entered_wait.set()
        return cancel_event.is_set()

    def cancel_soon() -> None:
        assert entered_wait.wait(1)
        time.sleep(0.05)
        cancel_event.set()

    thread = threading.Thread(target=cancel_soon)
    thread.start()
    try:
        locker.execute("BEGIN IMMEDIATE")
        with pytest.raises(ResourceAdmissionCancelledError):
            governor.acquire(1, timeout=2, owner_id="busy-cancel-owner", cancel_check=cancel_check)
    finally:
        if locker.in_transaction:
            locker.execute("ROLLBACK")
        locker.close()
        thread.join(timeout=2)

    assert not thread.is_alive()


@pytest.mark.parametrize("release_method", ["lease", "owner"])
def test_sqlite_reservation_release_retries_transient_busy_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    release_method: str,
) -> None:
    import sqlite3

    database = tmp_path / f"release-retry-{release_method}.db"
    governor = SQLiteResourceGovernor(
        database,
        10_000,
        poll_interval=0.005,
        sqlite_busy_timeout_s=0.005,
    )
    lease = governor.acquire(1_000, owner_id="release-owner")
    original_connect = sqlite3.connect
    busy_failures = 0

    class BusyOnceConnection(sqlite3.Connection):
        def execute(
            self,
            statement: str,
            parameters: tuple[object, ...] = (),
            /,
        ) -> sqlite3.Cursor:
            nonlocal busy_failures
            if statement.startswith("DELETE FROM resource_reservation") and busy_failures == 0:
                busy_failures += 1
                raise sqlite3.OperationalError("database is locked")
            return super().execute(statement, parameters)

    def connect_with_one_busy_failure(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs["factory"] = BusyOnceConnection
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect_with_one_busy_failure)

    if release_method == "lease":
        lease.release()
        assert lease._released
    else:
        assert governor.release_owner("release-owner") == 1

    assert busy_failures == 1
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_owner_release_lock_timeout_is_bounded_and_retryable(
    tmp_path: Path,
) -> None:
    import sqlite3
    import time

    database = tmp_path / "release-owner-timeout.db"
    governor = SQLiteResourceGovernor(
        database,
        10_000,
        poll_interval=0.005,
        sqlite_busy_timeout_s=0.005,
        sqlite_release_timeout_s=0.06,
    )
    governor.acquire(1_000, owner_id="blocked-owner")
    locker = sqlite3.connect(database, timeout=0, isolation_level=None)
    try:
        locker.execute("BEGIN IMMEDIATE")
        started = time.monotonic()
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            governor.release_owner("blocked-owner")
        assert time.monotonic() - started < 0.5
    finally:
        if locker.in_transaction:
            locker.execute("ROLLBACK")
        locker.close()

    assert governor.release_owner("blocked-owner") == 1
    assert governor.snapshot()["reserved_bytes"] == 0


def test_sqlite_release_timeout_must_be_finite_and_positive(tmp_path: Path) -> None:
    for invalid in (0, -0.01, float("inf"), float("nan"), True):
        with pytest.raises(ValueError, match="sqlite_release_timeout_s"):
            SQLiteResourceGovernor(
                tmp_path / f"release-timeout-{invalid}.db",
                10_000,
                sqlite_release_timeout_s=invalid,
            )


def test_sqlite_poll_interval_must_be_positive(tmp_path: Path) -> None:
    for invalid in (0, -0.01):
        with pytest.raises(ValueError, match="poll_interval"):
            SQLiteResourceGovernor(tmp_path / f"poll-{invalid}.db", 10_000, poll_interval=invalid)
