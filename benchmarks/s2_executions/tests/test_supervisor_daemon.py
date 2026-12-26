"""Tests for systemd owner validation and graceful Supervisor daemon lifecycle."""

# ruff: noqa: S101

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, ClassVar, cast

import pytest
from benchmarks.s2_executions import supervisor_daemon
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    supervisor_unit_name,
)
from benchmarks.s2_executions.supervisor_ipc import PeerCredentials
from benchmarks.s2_executions.supervisor_rpc import SupervisorRpcRequest

GENERATION_ID = "a" * 32


def _identity(
    *,
    generation_id: str = GENERATION_ID,
    main_pid: int | None = None,
    uid: int | None = None,
) -> SupervisorIdentity:
    return SupervisorIdentity(
        generation_id=generation_id,
        unit_name=supervisor_unit_name(generation_id),
        main_pid=os.getpid() if main_pid is None else main_pid,
        control_group=f"/user.slice/sensoriq-supervisor-{generation_id}.service",
        uid=os.geteuid() if uid is None else uid,
        process_start_time_ticks=12345,
    )


class FakeSupervisor:
    instances: ClassVar[list[FakeSupervisor]] = []

    def __init__(self, _db: Path, _workdir: Path, **_kwargs: Any) -> None:
        self.monitor_started = False
        self.close_calls = 0
        self.kwargs = _kwargs
        self.__class__.instances.append(self)

    def start_monitor(self) -> None:
        self.monitor_started = True

    def close(self) -> None:
        self.close_calls += 1


class FakeRpcServer:
    instances: ClassVar[list[FakeRpcServer]] = []

    def __init__(
        self,
        generation_id: str,
        *,
        runtime_dir: str | Path | None = None,
        timeout: float = 5.0,
    ) -> None:
        self.generation_id = generation_id
        self.runtime_dir = runtime_dir
        self.timeout = timeout
        self.closed = False
        self.calls = 0
        self.accept_timeouts: list[float | None] = []
        self.__class__.instances.append(self)

    @property
    def socket_path(self) -> Path:
        return Path("fake-supervisor-control.sock")

    def serve_once(
        self,
        handler: Any,
        *,
        timeout: float | None = None,
        accept_timeout: float | None = None,
    ) -> None:
        self.calls += 1
        self.accept_timeouts.append(accept_timeout)
        handler(
            SupervisorRpcRequest(
                generation_id=self.generation_id,
                request_id="b" * 32,
                operation="shutdown",
                arguments={},
            ),
            PeerCredentials(pid=os.getpid(), uid=os.geteuid(), gid=os.getegid()),
        )

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def _reset_fakes() -> None:
    FakeSupervisor.instances.clear()
    FakeRpcServer.instances.clear()


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_owner_identity_requires_the_current_process_and_exact_generation() -> None:
    identity = _identity()
    supervisor_daemon._require_current_owner_identity(identity, GENERATION_ID)

    with pytest.raises(SupervisorIdentityError, match="MainPID"):
        supervisor_daemon._require_current_owner_identity(
            _identity(main_pid=os.getpid() + 10_000),
            GENERATION_ID,
        )

    with pytest.raises(SupervisorIdentityError, match="autre génération"):
        supervisor_daemon._require_current_owner_identity(
            _identity(generation_id="c" * 32),
            GENERATION_ID,
        )


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_daemon_owns_supervisor_and_closes_after_shutdown_rpc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        supervisor_daemon,
        "capture_current_supervisor_identity",
        lambda _generation_id: _identity(),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "Supervisor",
        cast(Any, FakeSupervisor),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "UnixSupervisorRpcServer",
        cast(Any, FakeRpcServer),
    )

    daemon = supervisor_daemon.SupervisorDaemon(
        GENERATION_ID,
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        runtime_dir=tmp_path / "runtime",
        rpc_timeout=2,
    )
    assert daemon.socket_path == FakeRpcServer.instances[0].socket_path
    assert FakeSupervisor.instances[0].monitor_started
    assert not daemon.shutdown_requested

    daemon.serve_forever()

    assert daemon.shutdown_requested
    assert FakeRpcServer.instances[0].calls == 1
    assert FakeRpcServer.instances[0].accept_timeouts == [
        supervisor_daemon._RPC_ACCEPT_POLL_TIMEOUT_SECONDS
    ]
    assert FakeRpcServer.instances[0].closed
    assert FakeSupervisor.instances[0].close_calls == 1


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_daemon_refuses_to_start_outside_its_owner_unit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        supervisor_daemon,
        "capture_current_supervisor_identity",
        lambda _generation_id: _identity(main_pid=os.getpid() + 10_000),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "Supervisor",
        cast(Any, FakeSupervisor),
    )
    with pytest.raises(SupervisorIdentityError, match="MainPID"):
        supervisor_daemon.SupervisorDaemon(
            GENERATION_ID,
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
        )
    assert FakeSupervisor.instances == []


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_daemon_closes_supervisor_if_socket_bootstrap_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class BrokenServer:
        def __init__(
            self,
            _generation_id: str,
            *,
            runtime_dir: str | Path | None = None,
            timeout: float = 5.0,
        ) -> None:
            raise OSError("socket bind failed")

    monkeypatch.setattr(
        supervisor_daemon,
        "capture_current_supervisor_identity",
        lambda _generation_id: _identity(),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "Supervisor",
        cast(Any, FakeSupervisor),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "UnixSupervisorRpcServer",
        cast(Any, BrokenServer),
    )

    with pytest.raises(OSError, match="socket bind failed"):
        supervisor_daemon.SupervisorDaemon(
            GENERATION_ID,
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
        )
    assert FakeSupervisor.instances[0].monitor_started
    assert FakeSupervisor.instances[0].close_calls == 1


def test_parser_requires_generation_db_and_workdir() -> None:
    parser = supervisor_daemon._build_parser()
    args = parser.parse_args(
        [
            "--generation-id",
            GENERATION_ID,
            "--db",
            "queue.db",
            "--workdir",
            "work",
        ]
    )
    assert args.generation_id == GENERATION_ID
    assert args.db == Path("queue.db")
    assert args.workdir == Path("work")


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_systemd_backend_requires_an_explicit_positive_memory_max(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        supervisor_daemon,
        "capture_current_supervisor_identity",
        lambda _generation_id: _identity(),
    )
    with pytest.raises(ValueError, match="fourni explicitement"):
        supervisor_daemon.SupervisorDaemon(
            GENERATION_ID,
            db=tmp_path / "queue.db",
            workdir=tmp_path / "work",
            worker_backend_mode="systemd",
        )
    assert FakeSupervisor.instances == []


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="systemd daemon Linux uniquement",
)
def test_systemd_backend_is_opt_in_and_receives_owner_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity = _identity()
    created: dict[str, Any] = {}

    class FakeSystemdWorkerBackend:
        def __init__(self, owner: SupervisorIdentity, *, memory_max_bytes: int) -> None:
            created["identity"] = owner
            created["memory_max_bytes"] = memory_max_bytes

    monkeypatch.setattr(
        supervisor_daemon,
        "capture_current_supervisor_identity",
        lambda _generation_id: identity,
    )
    monkeypatch.setattr(supervisor_daemon, "Supervisor", cast(Any, FakeSupervisor))
    monkeypatch.setattr(
        supervisor_daemon,
        "UnixSupervisorRpcServer",
        cast(Any, FakeRpcServer),
    )
    monkeypatch.setattr(
        supervisor_daemon,
        "SystemdWorkerBackend",
        cast(Any, FakeSystemdWorkerBackend),
    )

    daemon = supervisor_daemon.SupervisorDaemon(
        GENERATION_ID,
        db=tmp_path / "queue.db",
        workdir=tmp_path / "work",
        worker_backend_mode="systemd",
        systemd_worker_memory_max_bytes=256 * 1024 * 1024,
    )

    assert created == {
        "identity": identity,
        "memory_max_bytes": 256 * 1024 * 1024,
    }
    assert FakeSupervisor.instances[0].kwargs["worker_backend"] is not None
    assert daemon.worker_backend_mode == "systemd"
    daemon.close()


def test_parser_keeps_popen_as_the_default_worker_backend() -> None:
    args = supervisor_daemon._build_parser().parse_args(
        [
            "--generation-id",
            GENERATION_ID,
            "--db",
            "queue.db",
            "--workdir",
            "work",
        ]
    )
    assert args.worker_backend == "popen"
    assert args.systemd_worker_memory_max_bytes is None
