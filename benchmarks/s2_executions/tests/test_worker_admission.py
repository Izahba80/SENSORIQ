# ruff: noqa: S101
"""Tests ciblés de l'ordre admission -> run_log -> tâche et des sorties d'attente."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from benchmarks.s2_executions import store, worker
from benchmarks.s2_executions.resource_governor import ResourceAdmissionCancelledError


class FakeHeartbeat:
    def __init__(self, *_args: object, **_kwargs: object) -> None:
        self.lost_event = threading.Event()
        self.paused = threading.Event()
        self.running = False
        self.failure_reason: str | None = None

    def start(self) -> None:
        self.running = True

    def wait_ready(self) -> bool:
        return True

    def stop(self, timeout: float = worker.HEARTBEAT_STOP_TIMEOUT_S) -> bool:
        self.running = False
        return True

    def is_alive(self) -> bool:
        return self.running

    def _fail(self, reason: str) -> None:
        self.failure_reason = reason
        self.lost_event.set()


def _args(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        worker_id="worker-instance-1",
        db="unused.db",
        scratch_dir=str(tmp_path / "scratch"),
        objects_dir=str(tmp_path / "objects"),
        heartbeat_s=0.01,
        synchronous="NORMAL",
        cancel_poll_ms=100,
        admission_timeout_s=5.0,
    )


def _claim() -> store.Claim:
    return store.Claim(
        id="execution-1",
        kind="admission_test",
        params={},
        attempt=1,
        estimated_bytes=4_096,
        heavy=True,
    )


def _install_common_mocks(monkeypatch: pytest.MonkeyPatch, events: list[str]) -> None:
    monkeypatch.setattr(worker, "Heartbeat", cast(Any, FakeHeartbeat))
    monkeypatch.setattr(worker, "CancelPoller", lambda *_args, **_kwargs: lambda: False)
    monkeypatch.setattr(
        worker.store,
        "record_run",
        lambda *_args, **_kwargs: events.append("record_run") or True,
    )
    monkeypatch.setattr(worker.store, "still_owner", lambda *_args, **_kwargs: True)
    monkeypatch.setattr(
        worker.store,
        "finish",
        lambda _conn, _exec, _worker, _attempt, state, *_args, **_kwargs: (
            events.append(f"finish:{state}") or True
        ),
    )
    monkeypatch.setattr(
        worker.store,
        "get",
        lambda *_args, **_kwargs: {"state": "succeeded"},
    )


def test_worker_admits_before_run_log_and_task_with_heartbeat_active(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    beats: list[FakeHeartbeat] = []

    class TrackedHeartbeat(FakeHeartbeat):
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            super().__init__()
            beats.append(self)

    class Governor:
        def acquire(
            self,
            estimated_bytes: int,
            *,
            heavy: bool,
            timeout: float,
            owner_id: str,
            cancel_check: Any,
        ) -> None:
            assert beats[-1].running
            assert estimated_bytes == 4_096
            assert heavy is True
            assert timeout == 5.0
            assert owner_id == "worker-instance-1"
            assert cancel_check() is False
            events.append("admit")

    _install_common_mocks(monkeypatch, events)
    monkeypatch.setattr(worker, "Heartbeat", cast(Any, TrackedHeartbeat))

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        events.append("task")

    monkeypatch.setitem(worker.TASKS, "admission_test", task)
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(_args(tmp_path), conn, _claim(), cast(Any, Governor()))
    finally:
        conn.close()

    assert outcome == "succeeded"
    assert events == ["admit", "record_run", "task", "finish:succeeded"]
    assert beats[0].running is False


def test_user_cancellation_during_admission_does_not_start_run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    _install_common_mocks(monkeypatch, events)
    monkeypatch.setattr(
        worker,
        "CancelPoller",
        lambda *_args, **_kwargs: lambda: True,
    )
    monkeypatch.setattr(
        worker.store,
        "get",
        lambda *_args, **_kwargs: {"state": "cancelled"},
    )

    class Governor:
        def acquire(self, *_args: object, cancel_check: Any, **_kwargs: object) -> None:
            events.append("admit_wait")
            if cancel_check():
                raise ResourceAdmissionCancelledError("cancelled")

    task_called = False

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setitem(worker.TASKS, "admission_test", task)
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(_args(tmp_path), conn, _claim(), cast(Any, Governor()))
    finally:
        conn.close()

    assert outcome == "cancelled"
    assert events == ["admit_wait", "finish:cancelled"]
    assert not task_called


def test_ownership_loss_during_admission_never_finalizes_stale_execution(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    _install_common_mocks(monkeypatch, events)
    beats: list[FakeHeartbeat] = []

    class LostHeartbeat(FakeHeartbeat):
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            super().__init__()
            beats.append(self)

    monkeypatch.setattr(worker, "Heartbeat", cast(Any, LostHeartbeat))

    class Governor:
        def acquire(self, *_args: object, cancel_check: Any, **_kwargs: object) -> None:
            beats[-1].lost_event.set()
            if cancel_check():
                raise ResourceAdmissionCancelledError("ownership lost")

    task_called = False

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setitem(worker.TASKS, "admission_test", task)
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(_args(tmp_path), conn, _claim(), cast(Any, Governor()))
    finally:
        conn.close()

    assert outcome == "lost_ownership"
    assert events == []
    assert not task_called
    assert beats[0].running is False


def test_admission_timeout_finalizes_failed_without_running_task(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    _install_common_mocks(monkeypatch, events)
    monkeypatch.setattr(
        worker.store,
        "get",
        lambda *_args, **_kwargs: {"state": "failed"},
    )

    class Governor:
        def acquire(self, *_args: object, **_kwargs: object) -> None:
            events.append("admit_wait")
            raise TimeoutError("budget unavailable")

    task_called = False

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setitem(worker.TASKS, "admission_test", task)
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(_args(tmp_path), conn, _claim(), cast(Any, Governor()))
    finally:
        conn.close()

    assert outcome == "failed"
    assert events == ["admit_wait", "finish:failed"]
    assert not task_called


def test_worker_adds_measured_baseline_to_task_estimate_before_admission(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    admitted_bytes: list[int] = []

    class Governor:
        def acquire(
            self,
            estimated_bytes: int,
            *,
            heavy: bool,
            timeout: float,
            owner_id: str,
            cancel_check: Any,
        ) -> None:
            admitted_bytes.append(estimated_bytes)

    _install_common_mocks(monkeypatch, events)
    monkeypatch.setitem(
        worker.TASKS,
        "admission_test",
        lambda _params, _ctx: events.append("task"),
    )
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(
            _args(tmp_path),
            conn,
            _claim(),
            cast(Any, Governor()),
            worker_baseline_bytes=8_192,
        )
    finally:
        conn.close()

    assert outcome == "succeeded"
    assert admitted_bytes == [4_096 + 8_192]
    assert events == ["record_run", "task", "finish:succeeded"]


def test_worker_baseline_measurement_returns_process_rss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        def memory_info(self) -> Any:
            return SimpleNamespace(rss=12_345)

    monkeypatch.setattr(worker.psutil, "Process", lambda: FakeProcess())

    assert worker._measure_worker_baseline_rss_bytes() == 12_345


def test_worker_baseline_measurement_rejects_invalid_rss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        def memory_info(self) -> Any:
            return SimpleNamespace(rss=0)

    monkeypatch.setattr(worker.psutil, "Process", lambda: FakeProcess())

    with pytest.raises(RuntimeError, match="RSS de base"):
        worker._measure_worker_baseline_rss_bytes()



def test_admission_rejects_task_when_worker_baseline_pushes_total_over_budget(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    finish_calls: list[tuple[str, dict[str, Any] | None]] = []
    _install_common_mocks(monkeypatch, events)
    monkeypatch.setattr(
        worker.store,
        "get",
        lambda *_args, **_kwargs: {"state": "failed"},
    )

    def finish(
        _conn: sqlite3.Connection,
        _execution_id: str,
        _worker_id: str,
        _attempt: int,
        state: str,
        error: dict[str, Any] | None = None,
        **_kwargs: object,
    ) -> bool:
        finish_calls.append((state, error))
        events.append(f"finish:{state}")
        return True

    monkeypatch.setattr(worker.store, "finish", finish)

    class Governor:
        def acquire(
            self,
            estimated_bytes: int,
            **_kwargs: object,
        ) -> None:
            assert estimated_bytes == 4_096 + 8_192
            raise ValueError("estimation supérieure au budget mémoire global")

    task_called = False

    def task(_params: dict[str, Any], _ctx: worker.TaskContext) -> None:
        nonlocal task_called
        task_called = True

    monkeypatch.setitem(worker.TASKS, "admission_test", task)
    conn = sqlite3.connect(":memory:")
    try:
        outcome = worker.run_claim(
            _args(tmp_path),
            conn,
            _claim(),
            cast(Any, Governor()),
            worker_baseline_bytes=8_192,
        )
    finally:
        conn.close()

    assert outcome == "failed"
    assert events == ["finish:failed"]
    assert finish_calls[0][0] == "failed"
    assert finish_calls[0][1] == {
        "code": "resource.admission_rejected",
        "type": "ValueError",
    }
    assert not task_called
