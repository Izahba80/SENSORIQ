# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""File d'exécutions du spike S2 (ADR-007) : sémantique, sans processus."""

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from benchmarks.s2_executions import store


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "queue.db"
    store.init_db(db)
    with closing(store.connect(db)) as connection:
        yield connection


def _simulate_unsafe_takeover_for_fencing_test(conn: sqlite3.Connection, job: str) -> None:
    """Simule un takeover interdit en production pour tester uniquement le fencing."""
    cur = conn.execute(
        "UPDATE execution SET state='queued', worker_id=NULL, heartbeat_at=NULL,"
        " started_at=NULL, result_sha256=NULL, error=?"
        " WHERE id=? AND state='running'",
        (json.dumps({"code": "orphaned", "requeued": True, "test_only": True}), job),
    )
    assert cur.rowcount == 1


def test_claim_respects_priority_then_age(conn: sqlite3.Connection) -> None:
    low_old = store.enqueue(conn, "noop", priority=0, now=1.0)
    high_new = store.enqueue(conn, "noop", priority=5, now=3.0)
    low_new = store.enqueue(conn, "noop", priority=0, now=2.0)
    order = []
    for _ in range(3):
        claim = store.claim(conn, "w")
        assert claim is not None
        order.append(claim.id)
    assert order == [high_new, low_old, low_new]
    assert store.claim(conn, "w") is None


def test_claim_is_exactly_once_under_thread_contention(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    with closing(store.connect(db)) as setup:
        ids = {store.enqueue(setup, "noop") for _ in range(120)}
    claimed: list[str] = []
    lock = threading.Lock()

    def worker(name: str) -> None:
        with closing(store.connect(db)) as mine:
            while (claim := store.claim(mine, name)) is not None:
                with lock:
                    claimed.append(claim.id)

    threads = [threading.Thread(target=worker, args=(f"w{i}",)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert sorted(claimed) == sorted(ids)  # ni doublon ni perte


def test_stale_worker_is_fenced_after_test_only_takeover(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    first = store.claim(conn, "w1", now=100.0)
    assert first is not None
    _simulate_unsafe_takeover_for_fencing_test(conn, job)
    second = store.claim(conn, "w2", now=201.0)
    assert second is not None
    assert second.attempt == 2
    # le premier worker (zombie) ne peut plus rien écrire
    assert store.heartbeat(conn, job, "w1", first.attempt) is False
    assert store.set_progress(conn, job, "w1", first.attempt, 0.5) is False
    assert store.finish(conn, job, "w1", first.attempt, "succeeded") is False
    assert store.finish(conn, job, "w2", second.attempt, "succeeded") is True
    assert store.get(conn, job)["state"] == "succeeded"


def test_still_owner_tracks_worker_attempt_and_state(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    first = store.claim(conn, "w1", now=100.0)
    assert first is not None
    assert store.still_owner(conn, job, "w1", 1) is True
    assert store.still_owner(conn, job, "w2", 1) is False  # autre worker
    assert store.still_owner(conn, job, "w1", 2) is False  # autre tentative
    assert store.sweep_orphans(conn, stale_before=200.0, now=200.0) == [job]
    assert store.still_owner(conn, job, "w1", 1) is False  # état terminal failed


def test_finish_records_the_result_pointer_in_the_same_guarded_statement(
    conn: sqlite3.Connection,
) -> None:
    job = store.enqueue(conn, "noop")
    first = store.claim(conn, "w1", now=100.0)
    assert first is not None
    _simulate_unsafe_takeover_for_fencing_test(conn, job)
    second = store.claim(conn, "w2", now=201.0)
    assert second is not None
    assert store.finish(conn, job, "w1", 1, "succeeded", result_sha256="old") is False
    assert store.get(conn, job)["result_sha256"] is None  # le zombie n'a rien écrit
    assert store.finish(conn, job, "w2", 2, "succeeded", result_sha256="new") is True
    assert store.get(conn, job)["result_sha256"] == "new"


def test_sweep_fails_stale_running_jobs_without_requeue(conn: sqlite3.Connection) -> None:
    stale = store.enqueue(conn, "noop")
    fresh = store.enqueue(conn, "noop")
    queued = store.enqueue(conn, "noop")
    store.claim(conn, "w1", now=10.0)
    store.claim(conn, "w2", now=10.0)
    store.heartbeat(conn, fresh, "w2", 1, now=95.0)
    swept = store.sweep_orphans(conn, stale_before=90.0, now=100.0)
    assert swept == [stale]
    row = store.get(conn, stale)
    assert row["state"] == "failed"
    assert json.loads(row["error"]) == {"code": "orphaned", "requeued": False}
    assert row["claim_count"] == 1
    remaining = store.claim(conn, "w3", now=101.0)
    assert remaining is not None
    assert remaining.id == queued  # seule la tâche déjà en file reste disponible
    assert store.claim(conn, "w4", now=102.0) is None
    assert store.get(conn, fresh)["state"] == "running"
    assert store.get(conn, queued)["state"] == "running"


def test_cancel_queued_is_immediate_and_running_sets_flag(conn: sqlite3.Connection) -> None:
    waiting = store.enqueue(conn, "noop")
    assert store.request_cancel(conn, waiting) == "cancelled"
    assert store.get(conn, waiting)["state"] == "cancelled"

    running = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    assert claim.id == running
    assert store.is_cancel_requested(conn, running) is False
    assert store.request_cancel(conn, running) == "running"
    assert store.is_cancel_requested(conn, running) is True

    store.finish(conn, running, "w", claim.attempt, "cancelled")
    assert store.request_cancel(conn, running) == "cancelled"  # déjà terminée : inchangée


def test_finish_rejects_non_terminal_state(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    with pytest.raises(ValueError, match="état terminal"):
        store.finish(conn, job, "w", claim.attempt, "running")
    assert store.get(conn, job)["state"] == "running"


def test_finish_rejects_result_for_failed_execution(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    with pytest.raises(ValueError, match="réservé"):
        store.finish(conn, job, "w", claim.attempt, "failed", result_sha256="not-a-success")
    assert store.get(conn, job)["state"] == "running"
    assert store.get(conn, job)["result_sha256"] is None


def test_force_finish_rejects_non_terminal_state_and_clears_result(
    conn: sqlite3.Connection,
) -> None:
    job = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    with pytest.raises(ValueError, match="état terminal"):
        store.force_finish_for_worker(conn, "w", "running", {"code": "invalid"})
    conn.execute("UPDATE execution SET result_sha256='stale' WHERE id=?", (job,))
    assert store.force_finish_for_worker(conn, "w", "failed", {"code": "orphaned"}) == [job]
    row = store.get(conn, job)
    assert row["state"] == "failed"
    assert row["result_sha256"] is None


def test_finish_cannot_be_applied_twice(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    assert store.finish(conn, job, "w", claim.attempt, "succeeded") is True
    assert store.finish(conn, job, "w", claim.attempt, "failed") is False
    assert store.get(conn, job)["state"] == "succeeded"


def test_run_log_rejects_a_second_run_of_the_same_attempt(conn: sqlite3.Connection) -> None:
    job = store.enqueue(conn, "noop")
    assert store.record_run(conn, job, 1, "w1") is True
    assert store.record_run(conn, job, 1, "w2") is False
    assert store.record_run(conn, job, 2, "w2") is True


def test_connect_rejects_unknown_synchronous_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="synchronous"):
        store.connect(tmp_path / "x.db", synchronous="DROP TABLE")


def test_finish_converts_late_cancelled_success_to_cancelled_without_result(
    conn: sqlite3.Connection,
) -> None:
    job = store.enqueue(conn, "noop")
    claim = store.claim(conn, "w")
    assert claim is not None
    assert store.request_cancel(conn, job) == "running"

    assert (
        store.finish(
            conn, job, "w", claim.attempt, "succeeded", result_sha256="must-not-be-published"
        )
        is True
    )

    row = store.get(conn, job)
    assert row["state"] == "cancelled"
    assert row["result_sha256"] is None


def test_init_db_adds_memory_columns_to_existing_database(tmp_path: Path) -> None:
    db = tmp_path / "legacy-queue.db"
    legacy = sqlite3.connect(db)
    legacy.execute(
        """
        CREATE TABLE execution (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            state TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 0,
            params TEXT NOT NULL,
            progress REAL,
            worker_id TEXT,
            claim_count INTEGER NOT NULL DEFAULT 0,
            cancel_requested INTEGER NOT NULL DEFAULT 0,
            heartbeat_at REAL,
            created_at REAL NOT NULL,
            started_at REAL,
            finished_at REAL,
            error TEXT,
            result_sha256 TEXT
        )
        """
    )
    legacy.execute(
        "INSERT INTO execution (id, kind, state, params, created_at) "
        "VALUES ('legacy-1', 'noop', 'queued', '{}', 1.0)"
    )
    legacy.commit()
    legacy.close()

    store.init_db(db)
    with closing(store.connect(db)) as migrated:
        columns = {row["name"] for row in migrated.execute("PRAGMA table_info(execution)")}
        row = store.get(migrated, "legacy-1")

    assert {"estimated_bytes", "heavy"} <= columns
    assert row["estimated_bytes"] == 0
    assert row["heavy"] == 0


def test_enqueue_validates_memory_metadata(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="estimated_bytes"):
        store.enqueue(conn, "noop", estimated_bytes=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="heavy"):
        store.enqueue(conn, "noop", heavy=1)  # type: ignore[arg-type]
