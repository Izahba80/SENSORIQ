"""Tests for RPC dispatch, worker lookup, and spawn idempotency."""

# ruff: noqa: S101

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, cast

import pytest
from benchmarks.s2_executions.supervisor import Supervisor, WorkerHandle
from benchmarks.s2_executions.supervisor_dispatcher import SupervisorRpcDispatcher
from benchmarks.s2_executions.supervisor_ipc import (
    PeerCredentials,
    SupervisorRpcCommandError,
)
from benchmarks.s2_executions.supervisor_rpc import (
    SupervisorRpcRequest,
    encode_request,
)

from sensoriq.execution.lifecycle import WorkerExitStatusUnavailableError

GENERATION_ID = "a" * 32
REQUEST_ID = "b" * 32
WORKER_UUID = "c" * 32
PEER = PeerCredentials(pid=1234, uid=1000, gid=1000)


class FakeLifecycle:
    def __init__(self, *, running: bool = True) -> None:
        self.running = running
        self.terminate_calls = 0

    @property
    def pid(self) -> int:
        return 4321

    @property
    def returncode(self) -> int | None:
        return None if self.running else 0

    def alive(self) -> bool:
        return self.running

    def wait(self, timeout: float | None = None) -> int:
        self.running = False
        return 0

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.running = False

    def contains(self, pid: int) -> bool:
        return pid == self.pid

    def active_processes(self) -> int:
        return int(self.running)

    def wait_for_empty(self, timeout: float) -> bool:
        return not self.running

    def memory_usage_mb(self) -> float:
        return 1.0

    def close(self) -> None:
        return None


class FakeSupervisor:
    def __init__(self) -> None:
        self.handles: list[WorkerHandle] = []
        self.monitor_error: str | None = None
        self.spawn_calls: list[tuple[str, dict[str, Any]]] = []
        self.kill_calls: list[tuple[str, str]] = []
        self.wait_all_calls: list[float] = []
        self.spawn_error: Exception | None = None
        self.wait_result = True

    def spawn(self, worker_id: str, **kwargs: Any) -> WorkerHandle:
        self.spawn_calls.append((worker_id, dict(kwargs)))
        if self.spawn_error is not None:
            raise self.spawn_error
        handle = WorkerHandle(
            worker_id=WORKER_UUID,
            worker_label=worker_id,
            lifecycle=cast(Any, FakeLifecycle()),
            spawned_at=123.5,
            stats_path=Path("worker.stats.json"),
            log_path=Path("worker.log"),
            generation_id=GENERATION_ID,
            supervisor_unit_name=f"sensoriq-supervisor-{GENERATION_ID}.service",
            unit_name=f"sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
            control_group=f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        )
        self.handles.append(handle)
        return handle

    def kill(self, handle: WorkerHandle, reason: str = "supervisor") -> None:
        self.kill_calls.append((handle.worker_id, reason))
        handle.killed = True
        handle.lifecycle.terminate()

    def wait_all(self, timeout: float) -> bool:
        self.wait_all_calls.append(timeout)
        return self.wait_result

    def stats(self, handle: WorkerHandle) -> dict[str, Any]:
        return {"worker_uuid": handle.worker_id, "runs": 3, "alive": handle.alive()}


def _request(
    operation: str,
    arguments: dict[str, Any] | None = None,
    *,
    request_id: str = REQUEST_ID,
    generation_id: str = GENERATION_ID,
) -> SupervisorRpcRequest:
    payload = encode_request(
        SupervisorRpcRequest(
            generation_id=generation_id,
            request_id=request_id,
            operation=operation,
            arguments={} if arguments is None else arguments,
        )
    )
    from benchmarks.s2_executions.supervisor_rpc import decode_request

    return decode_request(payload, expected_generation_id=GENERATION_ID)


def _dispatcher(
    supervisor: FakeSupervisor | None = None,
    *,
    max_spawn_requests: int = 8,
) -> tuple[SupervisorRpcDispatcher, FakeSupervisor]:
    fake = supervisor or FakeSupervisor()
    dispatcher = SupervisorRpcDispatcher(
        cast(Supervisor, fake),
        generation_id=GENERATION_ID,
        max_spawn_requests=max_spawn_requests,
    )
    return dispatcher, fake


def _call(
    dispatcher: SupervisorRpcDispatcher,
    operation: str,
    arguments: dict[str, Any] | None = None,
    *,
    request_id: str = REQUEST_ID,
) -> Any:
    return dispatcher(_request(operation, arguments, request_id=request_id), PEER)


def test_ping_and_status_are_scoped_to_generation() -> None:
    dispatcher, _ = _dispatcher()
    assert _call(dispatcher, "ping") == {"ok": True, "generation_id": GENERATION_ID}
    assert _call(dispatcher, "status") == {
        "generation_id": GENERATION_ID,
        "worker_count": 0,
        "alive_worker_count": 0,
        "monitor_failed": False,
        "shutdown_requested": False,
    }


def test_spawn_worker_maps_allowlisted_arguments_and_returns_worker_dto() -> None:
    dispatcher, supervisor = _dispatcher()
    result = _call(
        dispatcher,
        "spawn_worker",
        {
            "worker_label": "pool-0",
            "max_jobs": 2,
            "heartbeat_s": 0.75,
            "preimport": "numpy",
            "die_with_parent": False,
        },
    )
    assert result == {
        "generation_id": GENERATION_ID,
        "supervisor_unit_name": f"sensoriq-supervisor-{GENERATION_ID}.service",
        "worker_uuid": WORKER_UUID,
        "worker_label": "pool-0",
        "unit_name": f"sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "main_pid": 4321,
        "control_group": f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "pid": 4321,
        "returncode": None,
        "alive": True,
        "spawned_at": 123.5,
        "peak_rss_mb": 0.0,
        "peak_memory_mb": 0.0,
        "memory_source": "process_tree_rss",
        "killed": False,
        "pool_slot": None,
    }
    assert supervisor.spawn_calls == [
        (
            "pool-0",
            {
                "max_jobs": 2,
                "idle_exit": 2.0,
                "admission_timeout_s": 300.0,
                "heartbeat_s": 0.75,
                "cancel_poll_ms": 100,
                "poll_ms": 20,
                "preimport": "numpy",
                "os_limit_mb": 0,
                "os_mechanism": "none",
                "die_with_parent": False,
            },
        )
    ]


def test_spawn_retry_with_same_request_id_returns_cached_result() -> None:
    dispatcher, supervisor = _dispatcher()
    arguments = {"worker_label": "pool-1", "max_jobs": 1}
    first = _call(dispatcher, "spawn_worker", arguments)
    second = _call(dispatcher, "spawn_worker", arguments)

    assert first == second
    assert len(supervisor.spawn_calls) == 1
    assert dispatcher.spawn_request_count == 1


def test_spawn_request_id_cannot_be_reused_for_different_arguments() -> None:
    dispatcher, supervisor = _dispatcher()
    _call(dispatcher, "spawn_worker", {"worker_label": "pool-1"})
    with pytest.raises(SupervisorRpcCommandError, match="request_id"):
        _call(dispatcher, "spawn_worker", {"worker_label": "pool-2"})
    assert len(supervisor.spawn_calls) == 1


def test_spawn_failure_is_logged_cached_and_does_not_retry_side_effect(
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake = FakeSupervisor()
    fake.spawn_error = RuntimeError("internal details must not escape")
    dispatcher, _ = _dispatcher(fake)
    with caplog.at_level(logging.ERROR, logger="sensoriq.supervisor_dispatcher"):
        with pytest.raises(SupervisorRpcCommandError, match="Impossible de démarrer") as raised:
            _call(dispatcher, "spawn_worker", {"worker_label": "pool-1"})
        with pytest.raises(SupervisorRpcCommandError, match="Impossible de démarrer"):
            _call(dispatcher, "spawn_worker", {"worker_label": "pool-1"})
    assert "internal details must not escape" in caplog.text
    assert GENERATION_ID in caplog.text
    assert REQUEST_ID in caplog.text
    assert "internal details must not escape" not in str(raised.value)
    assert len(fake.spawn_calls) == 1


def test_spawn_idempotency_capacity_fails_closed_without_eviction() -> None:
    dispatcher, fake = _dispatcher(max_spawn_requests=1)
    _call(dispatcher, "spawn_worker", {"worker_label": "pool-1"}, request_id="b" * 32)
    with pytest.raises(SupervisorRpcCommandError, match="Capacité d'idempotence"):
        _call(dispatcher, "spawn_worker", {"worker_label": "pool-2"}, request_id="d" * 32)
    assert len(fake.spawn_calls) == 1
    # Replays remain available even after the cache reaches capacity.
    _call(dispatcher, "spawn_worker", {"worker_label": "pool-1"}, request_id="b" * 32)
    assert len(fake.spawn_calls) == 1


def test_kill_worker_and_unknown_worker_are_handled_explicitly() -> None:
    dispatcher, fake = _dispatcher()
    _call(dispatcher, "spawn_worker", {"worker_label": "worker"})
    result = _call(
        dispatcher,
        "kill_worker",
        {"worker_uuid": WORKER_UUID, "reason": "operator"},
        request_id="d" * 32,
    )
    assert result["alive"] is False
    assert fake.kill_calls == [(WORKER_UUID, "operator")]
    with pytest.raises(SupervisorRpcCommandError, match="Worker inconnu"):
        _call(dispatcher, "kill_worker", {"worker_uuid": "e" * 32}, request_id="f" * 32)


class UnloadedSystemdLifecycle(FakeLifecycle):
    """A stopped transient unit no longer exposes PID/exit properties."""

    def __init__(self) -> None:
        super().__init__()
        self.unloaded = False

    @property
    def pid(self) -> int:
        if self.unloaded:
            raise RuntimeError("unit has been unloaded")
        return super().pid

    @property
    def returncode(self) -> int | None:
        if self.unloaded:
            raise WorkerExitStatusUnavailableError("systemd exit status unavailable")
        return super().returncode

    def terminate(self) -> None:
        super().terminate()
        self.unloaded = True

    def alive(self) -> bool:
        return False if self.unloaded else super().alive()


def test_kill_worker_returns_stable_identity_after_systemd_unloads_unit() -> None:
    dispatcher, supervisor = _dispatcher()
    _call(dispatcher, "spawn_worker", {"worker_label": "systemd-worker"})
    handle = supervisor.handles[0]
    captured_pid = handle.main_pid
    handle.lifecycle = cast(Any, UnloadedSystemdLifecycle())

    result = _call(
        dispatcher,
        "kill_worker",
        {"worker_uuid": WORKER_UUID, "reason": "operator"},
        request_id="d" * 32,
    )

    assert result["pid"] == captured_pid
    assert result["main_pid"] == captured_pid
    assert result["returncode"] is None
    assert result["alive"] is False
    assert result["killed"] is True


def test_wait_all_list_workers_and_stats_operations() -> None:
    dispatcher, _ = _dispatcher()
    spawned = _call(dispatcher, "spawn_worker", {"worker_label": "worker"})
    assert _call(dispatcher, "wait_all", {"timeout_s": 2.5}, request_id="d" * 32) == {
        "completed": True,
        "timeout_s": 2.5,
    }
    workers = _call(dispatcher, "list_workers", request_id="e" * 32)
    assert workers["generation_id"] == GENERATION_ID
    assert workers["workers"][0]["worker_uuid"] == spawned["worker_uuid"]
    stats = _call(
        dispatcher,
        "stats",
        {"worker_uuid": WORKER_UUID},
        request_id="f" * 32,
    )
    assert stats == {"worker_uuid": WORKER_UUID, "runs": 3, "alive": True}


def test_shutdown_request_is_visible_without_closing_supervisor_inline() -> None:
    dispatcher, fake = _dispatcher()
    result = _call(dispatcher, "shutdown")
    assert result == {"accepted": True, "generation_id": GENERATION_ID}
    assert dispatcher.shutdown_requested
    assert not fake.kill_calls
    assert _call(dispatcher, "shutdown", request_id="d" * 32) == result


def test_dispatcher_rejects_other_generation() -> None:
    dispatcher, fake = _dispatcher()
    request = SupervisorRpcRequest(
        generation_id="e" * 32,
        request_id=REQUEST_ID,
        operation="ping",
        arguments={},
    )
    with pytest.raises(SupervisorRpcCommandError, match="Requête RPC invalide"):
        dispatcher(request, PEER)
    assert not fake.spawn_calls


def test_non_spawn_dispatch_rejects_unknown_worker() -> None:
    dispatcher, _ = _dispatcher()
    with pytest.raises(SupervisorRpcCommandError, match="Worker inconnu"):
        _call(
            dispatcher,
            "stats",
            {"worker_uuid": "e" * 32},
        )


def test_shutdown_event_is_thread_safe() -> None:
    dispatcher, _ = _dispatcher()
    thread = threading.Thread(target=lambda: _call(dispatcher, "shutdown"))
    thread.start()
    thread.join(timeout=1)
    assert not thread.is_alive()
    assert dispatcher.shutdown_requested
