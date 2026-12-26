"""Persistent, generation-scoped Unix socket transport for Supervisor RPC."""

from __future__ import annotations

import contextlib
import errno
import math
import os
import socket
import stat
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sensoriq.execution.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    supervisor_unit_name,
    verify_supervisor_process_identity,
)
from sensoriq.execution.supervisor_rpc import (
    MAX_MESSAGE_BYTES,
    JsonValue,
    SupervisorRpcError,
    SupervisorRpcRequest,
    SupervisorRpcResponse,
    decode_request,
    decode_response,
    encode_request,
    encode_response,
    new_request_id,
)

_HEADER = struct.Struct("!I")
_PEER_CREDENTIALS = struct.Struct("3i")
_DEFAULT_TIMEOUT_SECONDS = 5.0
_MAX_UNIX_PATH_BYTES = 107


class SupervisorIpcError(RuntimeError):
    """Socket transport, path security, or peer-authentication failure."""


def _unix_socket_family() -> int:
    """Return AF_UNIX only when the current platform exposes Unix sockets."""
    family = getattr(socket, "AF_UNIX", None)
    if not isinstance(family, int):
        raise SupervisorIpcError("AF_UNIX est requis pour le transport RPC Supervisor")
    return family


class SupervisorRpcCommandError(RuntimeError):
    """A command error safe to expose through the RPC response schema."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class PeerCredentials:
    """Peer identity authenticated by Linux SO_PEERCRED."""

    pid: int
    uid: int
    gid: int


@dataclass(frozen=True, slots=True)
class SupervisorRpcExchange:
    """One validated request, peer identity, and correlated response."""

    request: SupervisorRpcRequest
    peer: PeerCredentials
    response: SupervisorRpcResponse


type RpcHandler = Callable[[SupervisorRpcRequest, PeerCredentials], JsonValue]


def _validate_timeout(timeout: object) -> float:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout doit être un nombre fini strictement positif")
    return float(timeout)


def _validate_generation_id(generation_id: str) -> str:
    try:
        supervisor_unit_name(generation_id)
    except ValueError as error:
        raise SupervisorIpcError("generation_id invalide") from error
    return generation_id


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise SupervisorIpcError("expiration du délai IPC Supervisor")
    return remaining


# These budgets match SystemdWorkerController's default lifecycle limits:
# 15 s startup + 10 s cleanup for spawn, 10 s cleanup for kill, plus 5 s
# for IPC framing and response delivery.
_RPC_OPERATION_GRACE_SECONDS = 5.0
_WORKER_STARTUP_TIMEOUT_SECONDS = 15.0
_WORKER_CLEANUP_TIMEOUT_SECONDS = 10.0


def _rpc_timeout_for_request(
    request: SupervisorRpcRequest,
    *,
    default_timeout: float,
) -> float:
    """Return the same operation-aware deadline for the RPC client and server."""
    timeout = default_timeout
    if request.operation == "spawn_worker":
        timeout = max(
            timeout,
            _WORKER_STARTUP_TIMEOUT_SECONDS
            + _WORKER_CLEANUP_TIMEOUT_SECONDS
            + _RPC_OPERATION_GRACE_SECONDS,
        )
    elif request.operation == "kill_worker":
        timeout = max(
            timeout,
            _WORKER_CLEANUP_TIMEOUT_SECONDS + _RPC_OPERATION_GRACE_SECONDS,
        )
    elif request.operation == "wait_all":
        wait_timeout = request.arguments.get("timeout_s")
        if (
            not isinstance(wait_timeout, bool)
            and isinstance(wait_timeout, (int, float))
            and math.isfinite(wait_timeout)
            and wait_timeout >= 0
        ):
            timeout = max(timeout, float(wait_timeout) + _RPC_OPERATION_GRACE_SECONDS)
    return timeout


def _check_private_directory(path: Path, *, expected_uid: int) -> None:
    try:
        info = path.lstat()
    except OSError as error:
        raise SupervisorIpcError(f"répertoire IPC inaccessible: {path}") from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SupervisorIpcError(f"répertoire IPC non sûr: {path}")
    if info.st_uid != expected_uid:
        raise SupervisorIpcError(f"propriétaire inattendu du répertoire IPC: {path}")
    if stat.S_IMODE(info.st_mode) & 0o077:
        raise SupervisorIpcError(f"permissions IPC trop ouvertes: {path}")


def _create_private_directory(path: Path, *, expected_uid: int) -> None:
    created = False
    try:
        path.mkdir(mode=0o700)
        created = True
    except FileExistsError:
        pass
    except OSError as error:
        raise SupervisorIpcError(f"création du répertoire IPC impossible: {path}") from error
    if created:
        try:
            os.chmod(path, 0o700)
        except OSError as error:
            raise SupervisorIpcError(
                f"permissions du répertoire IPC impossibles: {path}"
            ) from error
    _check_private_directory(path, expected_uid=expected_uid)


def _peer_credentials(connection: socket.socket) -> PeerCredentials:
    if not hasattr(socket, "SO_PEERCRED"):
        raise SupervisorIpcError("SO_PEERCRED indisponible; refus fermé")
    try:
        raw = connection.getsockopt(
            socket.SOL_SOCKET,
            socket.SO_PEERCRED,
            _PEER_CREDENTIALS.size,
        )
    except OSError as error:
        raise SupervisorIpcError("lecture SO_PEERCRED impossible") from error
    if len(raw) != _PEER_CREDENTIALS.size:
        raise SupervisorIpcError("credentials SO_PEERCRED incomplets")
    pid, uid, gid = _PEER_CREDENTIALS.unpack(raw)
    if pid <= 1 or uid < 0 or gid < 0:
        raise SupervisorIpcError("credentials SO_PEERCRED invalides")
    return PeerCredentials(pid, uid, gid)


def _receive_exact(connection: socket.socket, size: int, deadline: float) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        connection.settimeout(_remaining(deadline))
        try:
            chunk = connection.recv(size - len(chunks))
        except TimeoutError as error:
            raise SupervisorIpcError("expiration de lecture IPC Supervisor") from error
        except OSError as error:
            raise SupervisorIpcError("lecture IPC Supervisor impossible") from error
        if not chunk:
            raise SupervisorIpcError("connexion IPC interrompue avant la fin de la trame")
        chunks.extend(chunk)
    return bytes(chunks)


def _receive_payload(connection: socket.socket, deadline: float) -> bytes:
    header = _receive_exact(connection, _HEADER.size, deadline)
    (length,) = _HEADER.unpack(header)
    if length == 0 or length > MAX_MESSAGE_BYTES:
        raise SupervisorIpcError("longueur de trame RPC invalide")
    return _receive_exact(connection, length, deadline)


def _send_payload(connection: socket.socket, payload: bytes, deadline: float) -> None:
    if not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise SupervisorIpcError("taille de payload RPC invalide")
    connection.settimeout(_remaining(deadline))
    try:
        connection.sendall(_HEADER.pack(len(payload)) + payload)
    except TimeoutError as error:
        raise SupervisorIpcError("expiration d'envoi IPC Supervisor") from error
    except OSError as error:
        raise SupervisorIpcError("envoi IPC Supervisor impossible") from error


def _socket_identity(path: Path, *, expected_uid: int) -> tuple[int, int]:
    try:
        info = path.lstat()
    except OSError as error:
        raise SupervisorIpcError("socket Supervisor absent ou inaccessible") from error
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISSOCK(info.st_mode):
        raise SupervisorIpcError("le chemin IPC ne désigne pas un socket Unix")
    if info.st_uid != expected_uid or stat.S_IMODE(info.st_mode) != 0o600:
        raise SupervisorIpcError("propriétaire ou permissions du socket IPC invalides")
    return info.st_dev, info.st_ino


def _prepare_socket_path(path: Path, *, expected_uid: int) -> None:
    """Remove only a proven stale socket owned by this UID; never unlink other files."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    except OSError as error:
        raise SupervisorIpcError("inspection du chemin socket impossible") from error
    if (
        stat.S_ISLNK(info.st_mode)
        or not stat.S_ISSOCK(info.st_mode)
        or info.st_uid != expected_uid
        or stat.S_IMODE(info.st_mode) != 0o600
    ):
        raise SupervisorIpcError("un objet non sûr occupe le chemin du socket Supervisor")

    probe = socket.socket(_unix_socket_family(), socket.SOCK_STREAM)
    try:
        probe.settimeout(0.2)
        try:
            probe.connect(str(path))
        except OSError as error:
            if error.errno not in {errno.ECONNREFUSED, errno.ENOENT}:
                raise SupervisorIpcError(
                    "impossible de déterminer si le socket existe déjà"
                ) from error
        else:
            raise SupervisorIpcError("un daemon Supervisor écoute déjà sur ce socket")
    finally:
        probe.close()

    try:
        current = path.lstat()
    except FileNotFoundError:
        return
    except OSError as error:
        raise SupervisorIpcError("relecture du socket obsolète impossible") from error
    if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
        raise SupervisorIpcError("le chemin du socket a changé pendant son inspection")
    if stat.S_ISSOCK(current.st_mode) and current.st_uid == expected_uid:
        path.unlink()
    else:
        raise SupervisorIpcError("le socket obsolète a été remplacé par un objet inattendu")


def _validate_socket_path(
    path: Path,
    *,
    generation_id: str,
    expected_uid: int,
) -> tuple[int, int]:
    if (
        path.name != "control.sock"
        or path.parent.name != generation_id
        or path.parent.parent.name != "sensoriq"
    ):
        raise SupervisorIpcError("chemin socket non canonique pour cette génération")
    _check_private_directory(path.parent.parent.parent, expected_uid=expected_uid)
    _check_private_directory(path.parent.parent, expected_uid=expected_uid)
    _check_private_directory(path.parent, expected_uid=expected_uid)
    if len(os.fsencode(path)) >= _MAX_UNIX_PATH_BYTES:
        raise SupervisorIpcError("chemin socket trop long pour AF_UNIX")
    return _socket_identity(path, expected_uid=expected_uid)


class UnixSupervisorRpcServer:
    """Persistent Unix socket endpoint scoped to one immutable Supervisor generation."""

    def __init__(
        self,
        generation_id: str,
        *,
        runtime_dir: str | Path | None = None,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self._generation_id = _validate_generation_id(generation_id)
        self._timeout = _validate_timeout(timeout)
        if not hasattr(socket, "AF_UNIX") or not hasattr(socket, "SO_PEERCRED"):
            raise SupervisorIpcError("AF_UNIX avec SO_PEERCRED est requis; refus fermé")
        if not hasattr(os, "geteuid"):
            raise SupervisorIpcError("UID effectif indisponible; refus fermé")
        self._uid = os.geteuid()
        runtime_value = (
            runtime_dir if runtime_dir is not None else os.environ.get("XDG_RUNTIME_DIR")
        )
        if not runtime_value:
            raise SupervisorIpcError("XDG_RUNTIME_DIR doit désigner un répertoire runtime privé")
        runtime_root = Path(runtime_value).expanduser().absolute()
        _check_private_directory(runtime_root, expected_uid=self._uid)
        app_directory = runtime_root / "sensoriq"
        generation_directory = app_directory / self.generation_id
        _create_private_directory(app_directory, expected_uid=self._uid)
        _create_private_directory(generation_directory, expected_uid=self._uid)

        self._socket_path = generation_directory / "control.sock"
        if len(os.fsencode(self._socket_path)) >= _MAX_UNIX_PATH_BYTES:
            raise SupervisorIpcError("chemin socket trop long pour AF_UNIX")
        _prepare_socket_path(self._socket_path, expected_uid=self._uid)
        self._listener: socket.socket | None = None
        self._closed = False
        self._socket_inode: tuple[int, int] | None = None

        listener = socket.socket(_unix_socket_family(), socket.SOCK_STREAM)
        try:
            listener.bind(str(self._socket_path))
            os.chmod(self._socket_path, 0o600)
            self._socket_inode = _socket_identity(self._socket_path, expected_uid=self._uid)
            listener.listen(16)
            self._listener = listener
        except (OSError, SupervisorIpcError) as error:
            listener.close()
            self.close()
            if isinstance(error, SupervisorIpcError):
                raise
            raise SupervisorIpcError("création du socket Supervisor impossible") from error

    @property
    def socket_path(self) -> Path:
        """Canonical filesystem path clients must validate before connecting."""
        if self._closed:
            raise SupervisorIpcError("serveur Supervisor déjà fermé")
        return self._socket_path

    @property
    def generation_id(self) -> str:
        return self._generation_id

    def serve_once(
        self,
        handler: RpcHandler,
        *,
        timeout: float | None = None,
        accept_timeout: float | None = None,
    ) -> SupervisorRpcExchange:
        """Accept one request with a separate poll timeout and RPC transaction budget."""
        if self._closed or self._listener is None:
            raise SupervisorIpcError("serveur Supervisor fermé")
        transaction_timeout = self._timeout
        if timeout is not None:
            transaction_timeout = min(transaction_timeout, _validate_timeout(timeout))
        effective_accept_timeout = (
            self._timeout if accept_timeout is None else _validate_timeout(accept_timeout)
        )
        connection: socket.socket | None = None
        try:
            self._listener.settimeout(effective_accept_timeout)
            try:
                connection, _ = self._listener.accept()
            except TimeoutError as error:
                raise SupervisorIpcError("expiration d'attente d'un client Supervisor") from error

            transaction_started = time.monotonic()
            request_deadline = transaction_started + transaction_timeout
            peer = _peer_credentials(connection)
            if peer.uid != self._uid:
                raise SupervisorIpcError("UID du client Supervisor différent de l'UID propriétaire")
            payload = _receive_payload(connection, request_deadline)
            request = decode_request(payload, expected_generation_id=self.generation_id)
            response_deadline = transaction_started + _rpc_timeout_for_request(
                request,
                default_timeout=transaction_timeout,
            )
            try:
                result = handler(request, peer)
                response = SupervisorRpcResponse(
                    self.generation_id,
                    request.request_id,
                    result=result,
                )
            except SupervisorRpcCommandError as error:
                response = SupervisorRpcResponse(
                    self.generation_id,
                    request.request_id,
                    error=SupervisorRpcError(error.code, error.message, error.retryable),
                )
            except Exception:
                response = SupervisorRpcResponse(
                    self.generation_id,
                    request.request_id,
                    error=SupervisorRpcError(
                        "supervisor.internal_error",
                        "Erreur interne du superviseur",
                        retryable=False,
                    ),
                )
            response_payload = encode_response(response)
            _send_payload(connection, response_payload, response_deadline)
            return SupervisorRpcExchange(request, peer, response)
        finally:
            if connection is not None:
                connection.close()

    def close(self) -> None:
        """Close listener and unlink only the socket inode created by this instance."""
        if self._closed:
            return
        self._closed = True
        if self._listener is not None:
            self._listener.close()
            self._listener = None
        try:
            info = self._socket_path.lstat()
        except (FileNotFoundError, AttributeError):
            return
        except OSError:
            return
        if (
            self._socket_inode == (info.st_dev, info.st_ino)
            and stat.S_ISSOCK(info.st_mode)
            and info.st_uid == self._uid
        ):
            with contextlib.suppress(OSError):
                self._socket_path.unlink()

    def __enter__(self) -> UnixSupervisorRpcServer:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


class UnixSupervisorRpcClient:
    """RPC client that verifies the server PID/UID using kernel peer credentials."""

    def __init__(
        self,
        socket_path: str | Path,
        *,
        supervisor_identity: SupervisorIdentity,
        timeout: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not isinstance(supervisor_identity, SupervisorIdentity):
            raise TypeError("supervisor_identity doit être un SupervisorIdentity vérifié")
        self.generation_id = _validate_generation_id(supervisor_identity.generation_id)
        if supervisor_identity.unit_name != supervisor_unit_name(self.generation_id):
            raise SupervisorIpcError("unité Supervisor non canonique dans l'identité attendue")
        if type(supervisor_identity.main_pid) is not int or supervisor_identity.main_pid <= 1:
            raise SupervisorIpcError("MainPID attendu invalide")
        if type(supervisor_identity.uid) is not int or supervisor_identity.uid < 0:
            raise SupervisorIpcError("UID attendu invalide")
        self._identity = supervisor_identity
        self._socket_path = Path(socket_path)
        self._timeout = _validate_timeout(timeout)
        if not hasattr(socket, "AF_UNIX") or not hasattr(socket, "SO_PEERCRED"):
            raise SupervisorIpcError("AF_UNIX avec SO_PEERCRED est requis; refus fermé")

    def call(
        self,
        operation: str,
        arguments: dict[str, JsonValue] | None = None,
        *,
        request_id: str | None = None,
    ) -> SupervisorRpcResponse:
        request = SupervisorRpcRequest(
            generation_id=self.generation_id,
            request_id=request_id or new_request_id(),
            operation=operation,
            arguments={} if arguments is None else arguments,
        )
        payload = encode_request(request)
        socket_inode = _validate_socket_path(
            self._socket_path,
            generation_id=self.generation_id,
            expected_uid=self._identity.uid,
        )
        deadline = time.monotonic() + _rpc_timeout_for_request(
            request,
            default_timeout=self._timeout,
        )
        connection = socket.socket(_unix_socket_family(), socket.SOCK_STREAM)
        try:
            connection.settimeout(_remaining(deadline))
            try:
                connection.connect(str(self._socket_path))
            except TimeoutError as error:
                raise SupervisorIpcError("expiration de connexion au daemon Supervisor") from error
            except OSError as error:
                raise SupervisorIpcError("connexion au daemon Supervisor impossible") from error
            peer = _peer_credentials(connection)
            if peer.pid != self._identity.main_pid:
                raise SupervisorIpcError("PID du pair serveur différent du MainPID systemd attendu")
            if peer.uid != self._identity.uid:
                raise SupervisorIpcError("UID du pair serveur différent de l'UID systemd attendu")
            try:
                verify_supervisor_process_identity(self._identity)
            except SupervisorIdentityError as error:
                raise SupervisorIpcError(
                    "l'identité du MainPID systemd a changé depuis son inspection"
                ) from error
            if _socket_identity(self._socket_path, expected_uid=self._identity.uid) != socket_inode:
                raise SupervisorIpcError("socket Supervisor remplacé pendant la connexion")
            _send_payload(connection, payload, deadline)
            response_payload = _receive_payload(connection, deadline)
            return decode_response(
                response_payload,
                expected_generation_id=self.generation_id,
                expected_request_id=request.request_id,
            )
        finally:
            connection.close()
