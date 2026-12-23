"""Transport socket Unix borné avec authentification du pair Linux.

Le contrôleur consomme une trame unique avant de publier le handle worker.
"""

from __future__ import annotations

import math
import os
import socket
import struct
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from sensoriq.execution.readiness import MAX_MESSAGE_BYTES

_HEADER = struct.Struct("!I")
_PEER_CREDENTIALS = struct.Struct("3i")
_DEFAULT_TIMEOUT_SECONDS = 5.0


class ReadinessTransportError(RuntimeError):
    """Erreur de création, d'attente, d'authentification ou de transfert."""


def _unix_socket_family() -> int:
    """Return AF_UNIX only on platforms that expose Unix-domain sockets."""
    family = getattr(socket, "AF_UNIX", None)
    if not isinstance(family, int):
        raise ReadinessTransportError("AF_UNIX est requis pour la readiness systemd")
    return family


@dataclass(frozen=True, slots=True)
class PeerCredentials:
    """Identité du processus pair fournie par le noyau Linux."""

    pid: int
    uid: int
    gid: int


@dataclass(frozen=True, slots=True)
class ReadinessFrame:
    """Payload brut accompagné des credentials du processus connecté."""

    payload: bytes
    peer: PeerCredentials


def _validate_timeout(timeout: float) -> None:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout doit être un nombre fini strictement positif")


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("délai readiness dépassé")
    return remaining


def _recv_exact(connection: socket.socket, size: int, deadline: float) -> bytes:
    chunks = bytearray()
    while len(chunks) < size:
        connection.settimeout(_remaining(deadline))
        try:
            chunk = connection.recv(size - len(chunks))
        except TimeoutError:
            raise
        except OSError as error:
            raise ReadinessTransportError(
                f"lecture socket readiness impossible: {error}"
            ) from error
        if not chunk:
            raise ReadinessTransportError(
                "connexion readiness interrompue avant la fin de la trame"
            )
        chunks.extend(chunk)
    return bytes(chunks)


def _get_peer_credentials(connection: socket.socket) -> PeerCredentials:
    """Lit les credentials authentifiés par le noyau sur le socket accepté."""
    if not hasattr(socket, "SO_PEERCRED"):
        raise ReadinessTransportError("SO_PEERCRED indisponible; refus fermé")
    try:
        raw = connection.getsockopt(
            socket.SOL_SOCKET,
            socket.SO_PEERCRED,
            _PEER_CREDENTIALS.size,
        )
    except OSError as error:
        raise ReadinessTransportError(f"lecture SO_PEERCRED impossible: {error}") from error
    if len(raw) != _PEER_CREDENTIALS.size:
        raise ReadinessTransportError("credentials SO_PEERCRED incomplets")
    pid, uid, gid = _PEER_CREDENTIALS.unpack(raw)
    if pid <= 1 or uid < 0 or gid < 0:
        raise ReadinessTransportError("credentials SO_PEERCRED invalides")
    return PeerCredentials(pid=pid, uid=uid, gid=gid)


class UnixReadinessServer:
    """Serveur Linux à usage unique, isolé dans un répertoire temporaire privé."""

    def __init__(self, *, timeout: float = _DEFAULT_TIMEOUT_SECONDS) -> None:
        _validate_timeout(timeout)
        if not hasattr(socket, "AF_UNIX"):
            raise ReadinessTransportError("les sockets Unix ne sont pas disponibles")
        if not hasattr(socket, "SO_PEERCRED") or not hasattr(os, "geteuid"):
            raise ReadinessTransportError("SO_PEERCRED indisponible; refus fermé")
        self._timeout = float(timeout)
        self._expected_uid = os.geteuid()
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="sr-")
        self._directory = Path(self._temporary_directory.name)
        self._socket_path = self._directory / "r.sock"
        self._listener: socket.socket | None = None
        self._consumed = False
        self._closed = False
        self._socket_identity: tuple[int, int] | None = None
        try:
            os.chmod(self._directory, 0o700)
            listener = socket.socket(_unix_socket_family(), socket.SOCK_STREAM)
            try:
                listener.bind(str(self._socket_path))
                os.chmod(self._socket_path, 0o600)
                info = self._socket_path.lstat()
                self._socket_identity = (info.st_dev, info.st_ino)
                listener.listen(1)
            except BaseException:
                listener.close()
                raise
            self._listener = listener
        except (OSError, NotImplementedError) as error:
            self.close()
            raise ReadinessTransportError(
                f"création du canal readiness impossible: {error}"
            ) from error

    @property
    def socket_path(self) -> Path:
        """Chemin à transmettre au client de cette tentative uniquement."""
        if self._closed:
            raise ReadinessTransportError("serveur readiness déjà fermé")
        return self._socket_path

    def receive(self, *, timeout: float | None = None) -> ReadinessFrame:
        """Accepte un pair avec un délai borné par le serveur et l'appelant."""
        if self._closed:
            raise ReadinessTransportError("serveur readiness fermé")
        if self._consumed:
            raise ReadinessTransportError("canal readiness déjà consommé")
        if self._listener is None:
            raise ReadinessTransportError("serveur readiness fermé")
        effective_timeout = self._timeout
        if timeout is not None:
            _validate_timeout(timeout)
            effective_timeout = min(effective_timeout, float(timeout))
        self._consumed = True
        deadline = time.monotonic() + effective_timeout
        connection: socket.socket | None = None
        try:
            self._listener.settimeout(_remaining(deadline))
            try:
                connection, _ = self._listener.accept()
                peer = _get_peer_credentials(connection)
                if peer.uid != self._expected_uid:
                    raise ReadinessTransportError(
                        "UID du pair readiness différent de l'UID du superviseur"
                    )
                header = _recv_exact(connection, _HEADER.size, deadline)
                (length,) = _HEADER.unpack(header)
                if length == 0 or length > MAX_MESSAGE_BYTES:
                    raise ReadinessTransportError("longueur de trame readiness invalide")
                payload = _recv_exact(connection, length, deadline)
                return ReadinessFrame(payload=payload, peer=peer)
            except TimeoutError as error:
                raise ReadinessTransportError(
                    "expiration du délai de réception readiness"
                ) from error
        finally:
            if connection is not None:
                connection.close()
            self._listener.close()
            self._listener = None

    def close(self) -> None:
        """Ferme le canal et ne retire que le socket créé par cette instance."""
        if self._closed:
            return
        self._closed = True
        if self._listener is not None:
            self._listener.close()
            self._listener = None
        try:
            info = self._socket_path.lstat()
        except FileNotFoundError:
            pass
        else:
            identity = (info.st_dev, info.st_ino)
            if self._socket_identity == identity:
                self._socket_path.unlink()
        self._temporary_directory.cleanup()

    def __enter__(self) -> UnixReadinessServer:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()


def send_readiness(
    socket_path: str | Path,
    payload: bytes,
    *,
    timeout: float = _DEFAULT_TIMEOUT_SECONDS,
) -> None:
    """Envoie un payload readiness avec préfixe de longueur réseau."""
    _validate_timeout(timeout)
    if not isinstance(payload, bytes) or not payload or len(payload) > MAX_MESSAGE_BYTES:
        raise ReadinessTransportError("taille du payload readiness invalide")
    deadline = time.monotonic() + float(timeout)
    connection = socket.socket(_unix_socket_family(), socket.SOCK_STREAM)
    try:
        connection.settimeout(_remaining(deadline))
        try:
            connection.connect(str(socket_path))
            connection.settimeout(_remaining(deadline))
            connection.sendall(_HEADER.pack(len(payload)) + payload)
        except TimeoutError as error:
            raise ReadinessTransportError("expiration du délai d'envoi readiness") from error
        except OSError as error:
            raise ReadinessTransportError(f"envoi socket readiness impossible: {error}") from error
    finally:
        connection.close()
