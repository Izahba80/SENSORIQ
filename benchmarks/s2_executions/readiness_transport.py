"""Transport socket Unix borné pour la readiness; aucune intégration worker/superviseur."""

from __future__ import annotations

import math
import os
import socket
import struct
import tempfile
import time
from pathlib import Path

from benchmarks.s2_executions.readiness import MAX_MESSAGE_BYTES

_HEADER = struct.Struct("!I")
_DEFAULT_TIMEOUT_SECONDS = 5.0


class ReadinessTransportError(RuntimeError):
    """Erreur de création, d'attente ou de transfert du message readiness."""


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


class UnixReadinessServer:
    """Serveur à usage unique, isolé dans un répertoire temporaire privé."""

    def __init__(self, *, timeout: float = _DEFAULT_TIMEOUT_SECONDS) -> None:
        _validate_timeout(timeout)
        if not hasattr(socket, "AF_UNIX"):
            raise ReadinessTransportError("les sockets Unix ne sont pas disponibles")
        self._timeout = float(timeout)
        self._temporary_directory = tempfile.TemporaryDirectory(prefix="sr-")
        self._directory = Path(self._temporary_directory.name)
        self._socket_path = self._directory / "r.sock"
        self._listener: socket.socket | None = None
        self._consumed = False
        self._closed = False
        self._socket_identity: tuple[int, int] | None = None
        try:
            if os.name == "posix":
                os.chmod(self._directory, 0o700)
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                listener.bind(str(self._socket_path))
                if os.name == "posix":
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

    def receive(self) -> bytes:
        """Accepte un seul client et retourne une trame brute bornée."""
        if self._closed:
            raise ReadinessTransportError("serveur readiness fermé")
        if self._consumed:
            raise ReadinessTransportError("canal readiness déjà consommé")
        if self._listener is None:
            raise ReadinessTransportError("serveur readiness fermé")
        self._consumed = True
        deadline = time.monotonic() + self._timeout
        connection: socket.socket | None = None
        try:
            self._listener.settimeout(_remaining(deadline))
            try:
                connection, _ = self._listener.accept()
                header = _recv_exact(connection, _HEADER.size, deadline)
                (length,) = _HEADER.unpack(header)
                if length == 0 or length > MAX_MESSAGE_BYTES:
                    raise ReadinessTransportError("longueur de trame readiness invalide")
                return _recv_exact(connection, length, deadline)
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
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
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
