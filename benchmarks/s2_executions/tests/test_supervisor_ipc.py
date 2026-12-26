"""Deterministic security tests for the generation-scoped Supervisor IPC transport."""

# ruff: noqa: S101

from __future__ import annotations

import hashlib
import os
import socket
import stat
import struct
import threading
import time
from pathlib import Path

import pytest
from benchmarks.s2_executions import supervisor_ipc
from benchmarks.s2_executions.supervisor_identity import (
    SupervisorIdentity,
    _read_process_snapshot,
    supervisor_unit_name,
)
from benchmarks.s2_executions.supervisor_ipc import (
    SupervisorIpcError,
    SupervisorRpcCommandError,
    UnixSupervisorRpcClient,
    UnixSupervisorRpcServer,
)
from benchmarks.s2_executions.supervisor_rpc import (
    MAX_MESSAGE_BYTES,
    SupervisorRpcRequest,
    encode_request,
)

pytestmark = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX") or not hasattr(socket, "SO_PEERCRED"),
    reason="AF_UNIX et SO_PEERCRED Linux sont requis",
)

GENERATION_ID = "a" * 32
REQUEST_ID = "b" * 32


def _private_runtime_root(path: Path) -> Path:
    token = hashlib.sha256(os.fsencode(path)).hexdigest()[:8]
    runtime_root = path.parent.parent / f"r-{token}"
    runtime_root.mkdir(mode=0o700, exist_ok=True)
    runtime_root.chmod(0o700)
    return runtime_root


def _identity(*, main_pid: int | None = None, uid: int | None = None) -> SupervisorIdentity:
    actual_pid = os.getpid()
    start_time, control_group, actual_uid = _read_process_snapshot(Path("/proc"), actual_pid)
    return SupervisorIdentity(
        generation_id=GENERATION_ID,
        unit_name=supervisor_unit_name(GENERATION_ID),
        main_pid=actual_pid if main_pid is None else main_pid,
        control_group=control_group,
        uid=actual_uid if uid is None else uid,
        process_start_time_ticks=start_time,
    )


def _start_server(
    server: UnixSupervisorRpcServer,
    handler,
) -> tuple[threading.Thread, list[object]]:
    outcomes: list[object] = []

    def run() -> None:
        try:
            outcomes.append(server.serve_once(handler))
        except BaseException as error:
            outcomes.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, outcomes


def test_server_client_round_trip_and_private_socket_permissions(tmp_path: Path) -> None:
    runtime_root = _private_runtime_root(tmp_path / "runtime")
    server = UnixSupervisorRpcServer(GENERATION_ID, runtime_dir=runtime_root, timeout=2)
    path = server.socket_path
    try:
        directory = path.parent
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert path.name == "control.sock"
        assert directory.name == GENERATION_ID

        thread, outcomes = _start_server(
            server,
            lambda request, peer: {
                "operation": request.operation,
                "request_id": request.request_id,
                "peer_pid": peer.pid,
            },
        )
        client = UnixSupervisorRpcClient(
            path,
            supervisor_identity=_identity(),
            timeout=2,
        )
        response = client.call("ping", request_id=REQUEST_ID)
        thread.join(timeout=3)

        assert not thread.is_alive()
        assert response.error is None
        assert response.result == {
            "operation": "ping",
            "request_id": REQUEST_ID,
            "peer_pid": os.getpid(),
        }
        assert len(outcomes) == 1
    finally:
        server.close()
    assert not path.exists()


def test_server_returns_sanitized_command_errors(tmp_path: Path) -> None:
    runtime_root = _private_runtime_root(tmp_path / "runtime")
    server = UnixSupervisorRpcServer(GENERATION_ID, runtime_dir=runtime_root, timeout=2)
    try:

        def fail(_request, _peer):
            raise SupervisorRpcCommandError(
                "worker.not_found",
                "Worker inconnu",
                retryable=False,
            )

        thread, outcomes = _start_server(server, fail)
        response = UnixSupervisorRpcClient(
            server.socket_path,
            supervisor_identity=_identity(),
            timeout=2,
        ).call("ping")
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert response.result is None
        assert response.error is not None
        assert response.error.code == "worker.not_found"
        assert response.error.message == "Worker inconnu"
        assert len(outcomes) == 1
    finally:
        server.close()


@pytest.mark.parametrize("mismatch", ["pid", "uid"])
def test_client_rejects_wrong_server_peer_credentials(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mismatch: str,
) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    if mismatch == "pid":
        expected_identity = _identity(main_pid=os.getpid() + 100_000)
        expected_error = "MainPID"
    else:
        # Keep the real filesystem owner UID so path validation reaches SO_PEERCRED.
        expected_identity = _identity()
        expected_error = "UID"
        original_peer_credentials = supervisor_ipc._peer_credentials

        def wrong_server_uid(connection: socket.socket) -> supervisor_ipc.PeerCredentials:
            credentials = original_peer_credentials(connection)
            try:
                peer_name = connection.getpeername()
            except OSError:
                return credentials
            if peer_name == str(server.socket_path):
                return supervisor_ipc.PeerCredentials(
                    pid=credentials.pid,
                    uid=credentials.uid + 1,
                    gid=credentials.gid,
                )
            return credentials

        monkeypatch.setattr(supervisor_ipc, "_peer_credentials", wrong_server_uid)

    thread, outcomes = _start_server(server, lambda _request, _peer: {"ok": True})
    try:
        client = UnixSupervisorRpcClient(
            server.socket_path,
            supervisor_identity=expected_identity,
            timeout=2,
        )
        with pytest.raises(SupervisorIpcError, match=expected_error):
            client.call("ping")
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(outcomes) == 1
        assert isinstance(outcomes[0], SupervisorIpcError)
    finally:
        server.close()


def test_server_rejects_request_from_another_generation(tmp_path: Path) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    thread, outcomes = _start_server(server, lambda _request, _peer: {"unexpected": True})
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(str(server.socket_path))
        foreign_request = SupervisorRpcRequest(
            generation_id="c" * 32,
            request_id=REQUEST_ID,
            operation="ping",
            arguments={},
        )
        payload = encode_request(foreign_request)
        connection.sendall(struct.pack("!I", len(payload)) + payload)
        connection.shutdown(socket.SHUT_WR)
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(outcomes) == 1
        assert isinstance(outcomes[0], ValueError)
        assert "autre génération" in str(outcomes[0])
    finally:
        connection.close()
        server.close()


def test_server_rejects_zero_length_frame(tmp_path: Path) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    thread, outcomes = _start_server(server, lambda _request, _peer: {"unexpected": True})
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(str(server.socket_path))
        connection.sendall(struct.pack("!I", 0))
        connection.shutdown(socket.SHUT_WR)
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(outcomes) == 1
        assert isinstance(outcomes[0], SupervisorIpcError)
        assert "longueur" in str(outcomes[0])
    finally:
        connection.close()
        server.close()


def test_server_rejects_oversized_frame(tmp_path: Path) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    thread, outcomes = _start_server(server, lambda _request, _peer: {"unexpected": True})
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(str(server.socket_path))
        connection.sendall(struct.pack("!I", MAX_MESSAGE_BYTES + 1))
        connection.shutdown(socket.SHUT_WR)
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(outcomes) == 1
        assert isinstance(outcomes[0], SupervisorIpcError)
        assert "longueur" in str(outcomes[0])
    finally:
        connection.close()
        server.close()


def test_server_timeout_is_bounded(tmp_path: Path) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=0.05,
    )
    started = time.monotonic()
    try:
        with pytest.raises(SupervisorIpcError, match="expiration"):
            server.serve_once(lambda _request, _peer: {"unused": True})
        assert time.monotonic() - started < 1
    finally:
        server.close()


def test_rpc_operation_timeouts_cover_worker_lifecycle_and_wait_all() -> None:
    spawn_request = SupervisorRpcRequest(
        GENERATION_ID,
        REQUEST_ID,
        "spawn_worker",
        {"worker_label": "worker"},
    )
    kill_request = SupervisorRpcRequest(
        GENERATION_ID,
        REQUEST_ID,
        "kill_worker",
        {"worker_uuid": "c" * 32},
    )
    wait_request = SupervisorRpcRequest(
        GENERATION_ID,
        REQUEST_ID,
        "wait_all",
        {"timeout_s": 120.5},
    )
    status_request = SupervisorRpcRequest(
        GENERATION_ID,
        REQUEST_ID,
        "status",
        {},
    )

    assert (
        supervisor_ipc._rpc_timeout_for_request(
            spawn_request,
            default_timeout=0.05,
        )
        == 30.0
    )
    assert (
        supervisor_ipc._rpc_timeout_for_request(
            kill_request,
            default_timeout=0.05,
        )
        == 15.0
    )
    assert (
        supervisor_ipc._rpc_timeout_for_request(
            wait_request,
            default_timeout=0.05,
        )
        == 125.5
    )
    assert (
        supervisor_ipc._rpc_timeout_for_request(
            status_request,
            default_timeout=0.05,
        )
        == 0.05
    )


def test_slow_spawn_handler_outlives_accept_poll_without_losing_response(
    tmp_path: Path,
) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=0.05,
    )
    outcomes: list[object] = []

    def handler(request, _peer):
        time.sleep(0.1)
        return {"request_id": request.request_id}

    def serve() -> None:
        try:
            outcomes.append(server.serve_once(handler, accept_timeout=0.01))
        except BaseException as error:
            outcomes.append(error)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        client = UnixSupervisorRpcClient(
            server.socket_path,
            supervisor_identity=_identity(),
            timeout=0.05,
        )
        response = client.call(
            "spawn_worker",
            {"worker_label": "delayed-worker"},
            request_id=REQUEST_ID,
        )
        thread.join(timeout=2)

        assert not thread.is_alive()
        assert response.error is None
        assert response.result == {"request_id": REQUEST_ID}
        assert len(outcomes) == 1
        exchange = outcomes[0]
        assert isinstance(exchange, supervisor_ipc.SupervisorRpcExchange)
        assert exchange.request.request_id == REQUEST_ID
    finally:
        server.close()


def test_server_refuses_symlink_at_socket_path(tmp_path: Path) -> None:
    runtime_root = _private_runtime_root(tmp_path / "runtime")
    app_directory = runtime_root / "sensoriq"
    app_directory.mkdir(mode=0o700)
    app_directory.chmod(0o700)
    generation_directory = app_directory / GENERATION_ID
    generation_directory.mkdir(mode=0o700)
    generation_directory.chmod(0o700)
    target = tmp_path / "target"
    target.write_text("keep", encoding="utf-8")
    socket_path = generation_directory / "control.sock"
    socket_path.symlink_to(target)

    with pytest.raises(SupervisorIpcError, match="objet non sûr"):
        UnixSupervisorRpcServer(GENERATION_ID, runtime_dir=runtime_root)

    assert socket_path.is_symlink()
    assert target.read_text(encoding="utf-8") == "keep"


def test_server_refuses_runtime_directory_with_broad_permissions(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir(mode=0o700)
    runtime_root.chmod(0o755)
    with pytest.raises(SupervisorIpcError, match="permissions IPC trop ouvertes"):
        UnixSupervisorRpcServer(GENERATION_ID, runtime_dir=runtime_root)


def test_client_refuses_socket_path_for_another_generation(tmp_path: Path) -> None:
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    try:
        foreign_identity = SupervisorIdentity(
            generation_id="c" * 32,
            unit_name=supervisor_unit_name("c" * 32),
            main_pid=os.getpid(),
            control_group="/user.slice/other.service",
            uid=os.geteuid(),
            process_start_time_ticks=12345,
        )
        client = UnixSupervisorRpcClient(
            server.socket_path,
            supervisor_identity=foreign_identity,
            timeout=1,
        )
        with pytest.raises(SupervisorIpcError, match="chemin socket non canonique"):
            client.call("ping")
    finally:
        server.close()


def test_client_rejects_stale_supervisor_process_snapshot(tmp_path: Path) -> None:
    actual_identity = _identity()
    stale_identity = SupervisorIdentity(
        generation_id=actual_identity.generation_id,
        unit_name=actual_identity.unit_name,
        main_pid=actual_identity.main_pid,
        control_group=actual_identity.control_group,
        uid=actual_identity.uid,
        process_start_time_ticks=actual_identity.process_start_time_ticks + 1,
    )
    server = UnixSupervisorRpcServer(
        GENERATION_ID,
        runtime_dir=_private_runtime_root(tmp_path / "runtime"),
        timeout=2,
    )
    thread, outcomes = _start_server(server, lambda _request, _peer: {"ok": True})
    try:
        client = UnixSupervisorRpcClient(
            server.socket_path,
            supervisor_identity=stale_identity,
            timeout=2,
        )
        with pytest.raises(SupervisorIpcError, match="identité du MainPID"):
            client.call("ping")
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(outcomes) == 1
        assert isinstance(outcomes[0], SupervisorIpcError)
    finally:
        server.close()
