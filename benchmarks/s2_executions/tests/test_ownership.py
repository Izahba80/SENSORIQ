# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Perte de propriété : le worker interrompt son travail, ne publie rien, ne touche pas à l'état."""

import argparse
import json
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from benchmarks.s2_executions import objects, store, worker
from benchmarks.s2_executions.tasks import TASKS, Cancelled, TaskContext


def _args(tmp_path: Path, worker_id: str, heartbeat_s: float = 0.05) -> argparse.Namespace:
    return argparse.Namespace(
        db=str(tmp_path / "queue.db"),
        worker_id=worker_id,
        objects_dir=str(tmp_path / "objects"),
        scratch_dir=str(tmp_path / "scratch"),
        heartbeat_s=heartbeat_s,
        synchronous="NORMAL",
        cancel_poll_ms=20,
    )


def _takeover(tmp_path: Path, job: str) -> store.Claim:
    """Un autre « nœud » balaie l'exécution, la remet en file et la reprend (tentative 2)."""
    with closing(store.connect(tmp_path / "queue.db")) as other:
        now = time.time()
        cur = other.execute(
            "UPDATE execution SET state='queued', worker_id=NULL, heartbeat_at=NULL,"
            " started_at=NULL, result_sha256=NULL, error=?"
            " WHERE id=? AND state='running'",
            (json.dumps({"code": "orphaned", "requeued": True, "test_only": True}), job),
        )
        assert cur.rowcount == 1
        claim = store.claim(other, "w2")
    assert claim is not None
    assert claim.attempt == 2
    return claim


def _run_in_thread(
    args: argparse.Namespace, claim: store.Claim, out: dict[str, str]
) -> threading.Thread:
    def target() -> None:
        with closing(store.connect(args.db)) as conn:
            out["outcome"] = worker.run_claim(args, conn, claim)

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread


def _assert_untouched_by_the_zombie(tmp_path: Path, job: str) -> None:
    """L'état final appartient à la tentative 2 ; rien n'a été publié ni laissé en scratch."""
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        row = store.get(conn, job)
    assert (row["state"], row["worker_id"], row["claim_count"]) == ("running", "w2", 2)
    assert row["result_sha256"] is None
    # Le takeover est simulé uniquement pour vérifier le fencing, jamais par l'API de production.
    assert json.loads(row["error"]) == {
        "code": "orphaned",
        "requeued": True,
        "test_only": True,
    }
    assert objects.count_objects(tmp_path / "objects") == 0
    assert not list((tmp_path / "scratch").rglob("*"))


def _claim_first(tmp_path: Path, kind: str) -> tuple[str, store.Claim]:
    store.init_db(tmp_path / "queue.db")
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        job = store.enqueue(conn, kind)
        claim = store.claim(conn, "w1")
    assert claim is not None
    return job, claim


def test_cooperative_task_is_interrupted_when_heartbeat_reports_the_loss(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()

    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        started.set()
        while not ctx.should_cancel():  # vrai aussi quand la propriété est perdue
            time.sleep(0.01)
        ctx.note({"attempt": ctx.attempt})  # tente de laisser un résultat derrière elle
        raise Cancelled

    monkeypatch.setitem(TASKS, "t_loop", task)
    job, claim = _claim_first(tmp_path, "t_loop")
    out: dict[str, str] = {}
    thread = _run_in_thread(_args(tmp_path, "w1"), claim, out)
    assert started.wait(5)
    _takeover(tmp_path, job)
    thread.join(10)
    assert not thread.is_alive()  # interruption contrôlée : le travail s'est arrêté
    assert out["outcome"] == "lost_ownership"  # et non « cancelled »
    _assert_untouched_by_the_zombie(tmp_path, job)


def test_blocking_task_that_finishes_after_the_loss_publishes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    release = threading.Event()

    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        started.set()
        release.wait(10)  # ne regarde jamais should_cancel : non interruptible
        ctx.note({"attempt": ctx.attempt})

    monkeypatch.setitem(TASKS, "t_block", task)
    job, claim = _claim_first(tmp_path, "t_block")
    out: dict[str, str] = {}
    # battement très lent : seul le contrôle de propriété avant publication peut protéger
    thread = _run_in_thread(_args(tmp_path, "w1", heartbeat_s=60), claim, out)
    assert started.wait(5)
    _takeover(tmp_path, job)
    release.set()
    thread.join(10)
    assert out["outcome"] == "lost_ownership"
    _assert_untouched_by_the_zombie(tmp_path, job)


def test_refused_progress_write_interrupts_the_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()
    published_after_loss: list[bool] = []

    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        started.set()
        while True:  # ne consulte jamais should_cancel : seule la progression la détrompe
            ctx.progress(0.1)
            time.sleep(0.01)
            published_after_loss.append(True)

    monkeypatch.setitem(TASKS, "t_progress", task)
    job, claim = _claim_first(tmp_path, "t_progress")
    out: dict[str, str] = {}
    thread = _run_in_thread(_args(tmp_path, "w1", heartbeat_s=60), claim, out)
    assert started.wait(5)
    _takeover(tmp_path, job)
    thread.join(10)
    assert not thread.is_alive()
    assert out["outcome"] == "lost_ownership"
    _assert_untouched_by_the_zombie(tmp_path, job)


def test_owner_publishes_normally(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        ctx.note({"attempt": ctx.attempt})

    monkeypatch.setitem(TASKS, "t_ok", task)
    job, claim = _claim_first(tmp_path, "t_ok")
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        outcome = worker.run_claim(_args(tmp_path, "w1"), conn, claim)
        row = store.get(conn, job)
    assert outcome == "succeeded"
    assert row["state"] == "succeeded"
    assert objects.read_json(tmp_path / "objects", row["result_sha256"]) == {"attempt": 1}
    assert not list((tmp_path / "scratch").rglob("*"))  # scratch nettoyé


def test_owner_that_is_cancelled_ends_cancelled_without_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = threading.Event()

    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        started.set()
        while not ctx.should_cancel():
            time.sleep(0.01)
        ctx.note({"attempt": ctx.attempt})
        raise Cancelled

    monkeypatch.setitem(TASKS, "t_cancel", task)
    job, claim = _claim_first(tmp_path, "t_cancel")
    out: dict[str, str] = {}
    thread = _run_in_thread(_args(tmp_path, "w1"), claim, out)
    assert started.wait(5)
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        store.request_cancel(conn, job)
    thread.join(10)
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        row = store.get(conn, job)
    assert out["outcome"] == "cancelled"  # propriétaire : annulation normale, pas une perte
    assert row["state"] == "cancelled"
    assert row["result_sha256"] is None  # une annulation ne publie rien
    assert objects.count_objects(tmp_path / "objects") == 0


def test_cancel_arriving_after_task_return_wins_atomic_finish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def task(params: dict[str, Any], ctx: TaskContext) -> None:
        ctx.note({"completed": True})

    monkeypatch.setitem(TASKS, "t_late_cancel", task)
    job, claim = _claim_first(tmp_path, "t_late_cancel")
    original_finish = store.finish

    def cancel_immediately_before_finish(
        conn: Any,
        exec_id: str,
        worker_id: str,
        attempt: int,
        state: str,
        error: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> bool:
        assert store.request_cancel(conn, exec_id) == "running"
        return original_finish(conn, exec_id, worker_id, attempt, state, error, **kwargs)

    monkeypatch.setattr(store, "finish", cancel_immediately_before_finish)
    with closing(store.connect(tmp_path / "queue.db")) as conn:
        outcome = worker.run_claim(_args(tmp_path, "w1"), conn, claim)
        row = store.get(conn, job)

    assert outcome == "cancelled"
    assert row["state"] == "cancelled"
    assert row["result_sha256"] is None
    # La promotion précède la finalisation SQL : l'objet reste orphelin si
    # l'annulation arrive à cet instant. La collecte sûre est différée.
    assert objects.count_objects(tmp_path / "objects") == 1
    orphan = next(path for path in (tmp_path / "objects").rglob("*") if path.is_file())
    assert objects.read_json(tmp_path / "objects", objects.sha256_of(orphan)) == {"completed": True}
