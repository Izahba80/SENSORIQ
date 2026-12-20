# ruff: noqa: S101
"""Contrats de disponibilité, de perte de propriété et d'arrêt du heartbeat."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from benchmarks.s2_executions import store, worker


def _heartbeat(
    monkeypatch: pytest.MonkeyPatch,
    callback: Callable[..., bool],
    *,
    interval: float = 0.01,
) -> worker.Heartbeat:
    connection = sqlite3.connect(":memory:", check_same_thread=False)
    monkeypatch.setattr(worker.store, "connect", lambda *_args, **_kwargs: connection)
    monkeypatch.setattr(worker.store, "heartbeat", callback)
    return worker.Heartbeat("queue.db", "execution-1", "worker-1", 1, interval, "NORMAL")


def test_connection_failure_fails_startup_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_connect(*_args: object, **_kwargs: object) -> sqlite3.Connection:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(worker.store, "connect", fail_connect)
    beat = worker.Heartbeat("queue.db", "execution-1", "worker-1", 1, 0.01, "NORMAL")

    beat.start()

    assert beat.ready_event.wait(1)
    assert not beat.wait_ready(0)
    assert beat.lost_event.is_set()
    assert beat.failure_reason == "heartbeat_sqlite_error:OperationalError"
    assert beat.stop()


def test_initial_heartbeat_confirms_ownership_before_readiness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def heartbeat(*_args: object, **_kwargs: object) -> bool:
        calls.append(1)
        return False

    beat = _heartbeat(monkeypatch, heartbeat)

    beat.start()

    assert beat.ready_event.wait(1)
    assert not beat.wait_ready(0)
    assert calls == [1]
    assert beat.failure_reason == "ownership_lost_at_startup"
    assert beat.stop()


def test_transient_operational_errors_are_retried_and_reset_after_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    recovered = threading.Event()

    def heartbeat(*_args: object, **_kwargs: object) -> bool:
        nonlocal calls
        calls += 1
        if calls in (2, 3):
            raise sqlite3.OperationalError("database is locked")
        if calls >= 4:
            recovered.set()
        return True

    beat = _heartbeat(monkeypatch, heartbeat)

    beat.start()
    try:
        assert beat.wait_ready(1)
        assert recovered.wait(1)
        assert not beat.lost_event.is_set()
        assert beat.failure_reason is None
    finally:
        assert beat.stop()


def test_persistent_operational_errors_fail_closed_after_bounded_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def heartbeat(*_args: object, **_kwargs: object) -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            return True
        raise sqlite3.OperationalError("database is locked")

    beat = _heartbeat(monkeypatch, heartbeat, interval=0.005)

    beat.start()

    assert beat.wait_ready(1)
    assert beat.lost_event.wait(1)
    assert calls == worker.HEARTBEAT_MAX_CONSECUTIVE_ERRORS + 1
    assert beat.failure_reason == "heartbeat_operational_error_limit:OperationalError"
    assert beat.stop()


def test_stop_timeout_marks_heartbeat_lost_until_thread_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0
    entered = threading.Event()
    release = threading.Event()

    def heartbeat(*_args: object, **_kwargs: object) -> bool:
        nonlocal calls
        calls += 1
        if calls == 1:
            return True
        entered.set()
        release.wait()
        return True

    beat = _heartbeat(monkeypatch, heartbeat, interval=0.005)
    beat.start()

    assert beat.wait_ready(1)
    assert entered.wait(1)
    assert not beat.stop(timeout=0.01)
    assert beat.lost_event.is_set()
    assert beat.failure_reason == "heartbeat_stop_timeout"

    release.set()
    assert beat.stop(timeout=1)
    assert not beat.is_alive()


def test_run_claim_does_not_start_task_without_heartbeat_readiness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    task_called = False

    class FailedHeartbeat:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.lost_event = threading.Event()
            self.paused = threading.Event()

        def start(self) -> None:
            self.lost_event.set()

        def wait_ready(self) -> bool:
            return False

        def stop(self) -> bool:
            return True

        def is_alive(self) -> bool:
            return False

        def _fail(self, _reason: str) -> None:
            self.lost_event.set()

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setattr(worker, "Heartbeat", cast(Any, FailedHeartbeat))
    monkeypatch.setitem(worker.TASKS, "heartbeat_gate_test", task)
    args = SimpleNamespace(
        worker_id="worker-1",
        db="unused.db",
        scratch_dir=str(tmp_path / "scratch"),
        objects_dir=str(tmp_path / "objects"),
        heartbeat_s=0.01,
        synchronous="NORMAL",
        cancel_poll_ms=100,
    )
    claim = store.Claim(
        id="execution-1",
        kind="heartbeat_gate_test",
        params={},
        attempt=1,
        estimated_bytes=0,
        heavy=False,
    )
    conn = sqlite3.connect(":memory:")

    try:
        outcome = worker.run_claim(args, conn, claim)
    finally:
        conn.close()

    assert outcome == "lost_ownership"
    assert not task_called


def test_run_claim_aborts_worker_when_heartbeat_thread_cannot_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    task_called = False

    class StuckHeartbeat:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.lost_event = threading.Event()
            self.paused = threading.Event()

        def start(self) -> None:
            return None

        def wait_ready(self) -> bool:
            return True

        def stop(self, timeout: float = worker.HEARTBEAT_STOP_TIMEOUT_S) -> bool:
            return False

        def is_alive(self) -> bool:
            return True

        def _fail(self, _reason: str) -> None:
            self.lost_event.set()

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setattr(worker, "Heartbeat", cast(Any, StuckHeartbeat))
    monkeypatch.setattr(worker.store, "record_run", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(worker.store, "is_cancel_requested", lambda *_args: False)
    monkeypatch.setitem(worker.TASKS, "heartbeat_stuck_test", task)
    args = SimpleNamespace(
        worker_id="worker-1",
        db="unused.db",
        scratch_dir=str(tmp_path / "scratch"),
        objects_dir=str(tmp_path / "objects"),
        heartbeat_s=0.01,
        synchronous="NORMAL",
        cancel_poll_ms=100,
    )
    claim = store.Claim(
        id="execution-1",
        kind="heartbeat_stuck_test",
        params={},
        attempt=1,
        estimated_bytes=0,
        heavy=False,
    )
    conn = sqlite3.connect(":memory:")

    try:
        with pytest.raises(RuntimeError, match="heartbeat thread did not stop"):
            worker.run_claim(args, conn, claim)
    finally:
        conn.close()

    assert task_called
