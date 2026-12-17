# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Contrat de soumission : estimation, refus préalable et persistance."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from benchmarks.s2_executions import store
from benchmarks.s2_executions.submission import SubmissionRejectedError, SubmissionService
from benchmarks.s2_executions.tasks import MB


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = tmp_path / "submission.db"
    store.init_db(db)
    with closing(store.connect(db)) as connection:
        yield connection


def test_submit_persists_estimate_and_heavy_flag(conn: sqlite3.Connection) -> None:
    service = SubmissionService(conn, budget_bytes=256 * MB)

    execution_id = service.submit("mem_spike", {"mb": 128})
    row = store.get(conn, execution_id)

    assert row["state"] == "queued"
    assert row["estimated_bytes"] == 128 * MB
    assert row["heavy"] == 1

    claim = store.claim(conn, "worker-1")
    assert claim is not None
    assert claim.id == execution_id
    assert claim.estimated_bytes == 128 * MB
    assert claim.heavy is True


def test_submit_accepts_zero_incremental_memory(conn: sqlite3.Connection) -> None:
    execution_id = SubmissionService(conn, budget_bytes=1).submit("noop")
    claim = store.claim(conn, "worker-1")

    assert claim is not None
    assert claim.id == execution_id
    assert claim.estimated_bytes == 0
    assert claim.heavy is False


def test_submit_rejects_over_budget_before_database_insert(conn: sqlite3.Connection) -> None:
    service = SubmissionService(conn, budget_bytes=64 * MB)

    with pytest.raises(SubmissionRejectedError, match=r"submission\.memory_budget_exceeded"):
        service.submit("mem_spike", {"mb": 128})

    assert conn.execute("SELECT count(*) FROM execution").fetchone()[0] == 0


def test_submit_rejects_unknown_task_before_database_insert(conn: sqlite3.Connection) -> None:
    service = SubmissionService(conn, budget_bytes=64 * MB)

    with pytest.raises(ValueError, match="tâche inconnue"):
        service.submit("unknown_task")

    assert conn.execute("SELECT count(*) FROM execution").fetchone()[0] == 0


@pytest.mark.parametrize("budget", [0, -1, True, 1.5])
def test_submission_service_rejects_invalid_budget(
    conn: sqlite3.Connection, budget: object
) -> None:
    with pytest.raises(ValueError, match="budget_bytes"):
        SubmissionService(conn, budget_bytes=budget)  # type: ignore[arg-type]
