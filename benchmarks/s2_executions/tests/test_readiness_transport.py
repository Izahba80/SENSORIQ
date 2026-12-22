"""Tests déterministes du transport socket Unix et de l'authentification du pair."""

# ruff: noqa: S101

import os
import socket
import struct
import threading
import time
from pathlib import Path

import pytest
from benchmarks.s2_executions import readiness, readiness_transport
from benchmarks.s2_executions.supervisor_identity import worker_unit_name

_SAMPLE_CREDENTIAL = "test-token-value"
_GENERATION_ID = "a" * 32
_WORKER_UUID = "b" * 32
_WORKER_UNIT = worker_unit_name(_GENERATION_ID, _WORKER_UUID)


pytestmark = pytest.mark.skipif(
    not hasattr(socket, "AF_UNIX") or not hasattr(socket, "SO_PEERCRED"),
    reason="AF_UNIX avec SO_PEERCRED Linux est requis",
)


def _payload(worker_pid: int | None = None) -> bytes:
    return readiness.encode_message(
        readiness.ReadinessMessage(
            generation_id=_GENERATION_ID,
            worker_uuid=_WORKER_UUID,
            instance_id="attempt-123",
            token=_SAMPLE_CREDENTIAL,
            worker_pid=worker_pid if worker_pid is not None else os.getpid(),
            worker_unit=_WORKER_UNIT,
        )
    )


def _decode_from_frame(frame: readiness_transport.ReadinessFrame) -> readiness.ReadinessMessage:
    return readiness.decode_message_from_peer(
        frame.payload,
        peer_pid=frame.peer.pid,
        expected_generation_id=_GENERATION_ID,
        expected_worker_uuid=_WORKER_UUID,
        expected_instance_id="attempt-123",
        expected_token=_SAMPLE_CREDENTIAL,
        expected_worker_unit=_WORKER_UNIT,
    )


def test_server_receives_framed_payload_and_authenticated_peer() -> None:
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        path = server.socket_path
        received: list[readiness_transport.ReadinessFrame] = []
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                received.append(server.receive())
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=receive)
        thread.start()
        readiness_transport.send_readiness(path, _payload(), timeout=2)
        thread.join(timeout=3)

        assert not thread.is_alive()
        assert not failures
        assert len(received) == 1
        frame = received[0]
        assert frame.payload == _payload()
        assert frame.peer.pid == os.getpid()
        assert frame.peer.uid == os.geteuid()
        assert frame.peer.gid == os.getegid()
        assert _decode_from_frame(frame).worker_pid == frame.peer.pid
        assert path.exists()
    assert not path.exists()
    assert not path.parent.exists()


def test_server_directory_and_socket_permissions_are_private() -> None:
    with readiness_transport.UnixReadinessServer() as server:
        assert server.socket_path.parent.stat().st_mode & 0o777 == 0o700
        assert server.socket_path.stat().st_mode & 0o777 == 0o600


def test_server_rejects_second_receive() -> None:
    with readiness_transport.UnixReadinessServer(timeout=1) as server:
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                server.receive()
            except BaseException as error:
                failures.append(error)

        receiver = threading.Thread(target=receive)
        receiver.start()
        readiness_transport.send_readiness(server.socket_path, _payload(), timeout=1)
        receiver.join(timeout=2)
        assert not receiver.is_alive()
        with pytest.raises(readiness_transport.ReadinessTransportError, match="consommé"):
            server.receive()


def test_server_rejects_zero_length_frame() -> None:
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                server.receive()
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=receive)
        thread.start()
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(server.socket_path))
        client.sendall(struct.pack("!I", 0))
        client.close()
        thread.join(timeout=2)
        assert len(failures) == 1
        assert isinstance(failures[0], readiness_transport.ReadinessTransportError)
        assert "longueur" in str(failures[0])


def test_server_rejects_oversized_frame_before_reading_body() -> None:
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                server.receive()
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=receive)
        thread.start()
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(server.socket_path))
        client.sendall(struct.pack("!I", readiness.MAX_MESSAGE_BYTES + 1))
        client.close()
        thread.join(timeout=2)
        assert len(failures) == 1
        assert isinstance(failures[0], readiness_transport.ReadinessTransportError)
        assert "longueur" in str(failures[0])


def test_server_rejects_truncated_frame() -> None:
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                server.receive()
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=receive)
        thread.start()
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(str(server.socket_path))
        client.sendall(struct.pack("!I", 5) + b"ab")
        client.close()
        thread.join(timeout=2)
        assert len(failures) == 1
        assert isinstance(failures[0], readiness_transport.ReadinessTransportError)
        assert "interrompue" in str(failures[0])


def test_server_connection_timeout_is_bounded() -> None:
    with readiness_transport.UnixReadinessServer(timeout=0.05) as server:
        started = time.monotonic()
        with pytest.raises(readiness_transport.ReadinessTransportError, match="expiration"):
            server.receive()
        assert time.monotonic() - started < 1


def test_server_rejects_peer_with_different_uid(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        readiness_transport,
        "_get_peer_credentials",
        lambda _connection: readiness_transport.PeerCredentials(
            pid=os.getpid(),
            uid=os.geteuid() + 1,
            gid=os.getegid(),
        ),
    )
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        failures: list[BaseException] = []

        def receive() -> None:
            try:
                server.receive()
            except BaseException as error:
                failures.append(error)

        thread = threading.Thread(target=receive)
        thread.start()
        readiness_transport.send_readiness(server.socket_path, _payload(), timeout=2)
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert len(failures) == 1
        assert isinstance(failures[0], readiness_transport.ReadinessTransportError)
        assert "UID" in str(failures[0])


def test_server_fails_closed_without_so_peercred(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(socket, "SO_PEERCRED")
    with pytest.raises(readiness_transport.ReadinessTransportError, match="SO_PEERCRED"):
        readiness_transport.UnixReadinessServer()


def test_protocol_rejects_claimed_pid_different_from_kernel_peer() -> None:
    payload = _payload(worker_pid=os.getpid() + 10000)
    with pytest.raises(readiness.ReadinessProtocolError, match="PID worker déclaré"):
        readiness.decode_message_from_peer(
            payload,
            peer_pid=os.getpid(),
            expected_generation_id=_GENERATION_ID,
            expected_worker_uuid=_WORKER_UUID,
            expected_instance_id="attempt-123",
            expected_token=_SAMPLE_CREDENTIAL,
            expected_worker_unit=_WORKER_UNIT,
        )


def test_protocol_rejects_invalid_peer_pid() -> None:
    with pytest.raises(readiness.ReadinessProtocolError, match="PID du pair"):
        readiness.decode_message_from_peer(
            _payload(),
            peer_pid=True,
            expected_generation_id=_GENERATION_ID,
            expected_worker_uuid=_WORKER_UUID,
            expected_instance_id="attempt-123",
            expected_token=_SAMPLE_CREDENTIAL,
            expected_worker_unit=_WORKER_UNIT,
        )


@pytest.mark.parametrize("timeout", [0, -1, True, float("inf"), float("nan"), "1"])
def test_invalid_timeout_is_rejected(timeout: object) -> None:
    with pytest.raises(ValueError, match="timeout"):
        readiness_transport.UnixReadinessServer(timeout=timeout)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "payload",
    [b"", b"x" * (readiness.MAX_MESSAGE_BYTES + 1), "text"],
)
def test_client_rejects_invalid_payload(payload: object, tmp_path: Path) -> None:
    with pytest.raises(readiness_transport.ReadinessTransportError, match="payload"):
        readiness_transport.send_readiness(
            tmp_path / "missing.sock",
            payload,
            timeout=1,  # type: ignore[arg-type]
        )


def test_server_call_timeout_can_shorten_configured_server_timeout() -> None:
    with readiness_transport.UnixReadinessServer(timeout=2) as server:
        started = time.monotonic()
        with pytest.raises(readiness_transport.ReadinessTransportError, match="expiration"):
            server.receive(timeout=0.05)
        assert time.monotonic() - started < 1
