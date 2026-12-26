"""Generation-owned Supervisor daemon entrypoint for the T-008 systemd host."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
import threading
from pathlib import Path
from typing import Any

from sensoriq.execution.supervisor import Supervisor
from sensoriq.execution.supervisor_dispatcher import SupervisorRpcDispatcher
from sensoriq.execution.supervisor_identity import (
    SupervisorIdentity,
    SupervisorIdentityError,
    capture_current_supervisor_identity,
    supervisor_unit_name,
)
from sensoriq.execution.supervisor_ipc import (
    SupervisorIpcError,
    UnixSupervisorRpcServer,
)
from sensoriq.execution.supervisor_rpc import SupervisorRpcProtocolError
from sensoriq.execution.systemd_worker_backend import SystemdWorkerBackend

_LOG = logging.getLogger("sensoriq.supervisor_daemon")
_RPC_ACCEPT_POLL_TIMEOUT_SECONDS = 0.5
_ACCEPT_TIMEOUT_MESSAGE = "expiration d'attente d'un client Supervisor"


def _require_current_owner_identity(
    identity: SupervisorIdentity,
    generation_id: str,
) -> None:
    """Require this process to be the verified MainPID of the requested generation."""
    try:
        expected_unit = supervisor_unit_name(generation_id)
    except ValueError as error:
        raise SupervisorIdentityError("generation_id du daemon invalide") from error
    if identity.generation_id != generation_id or identity.unit_name != expected_unit:
        raise SupervisorIdentityError("l'identité systemd appartient à une autre génération")
    if identity.main_pid != os.getpid():
        raise SupervisorIdentityError(
            "le processus daemon n'est pas le MainPID de son unité systemd"
        )
    get_effective_uid = getattr(os, "geteuid", None)
    if get_effective_uid is None or identity.uid != get_effective_uid():
        raise SupervisorIdentityError(
            "l'UID de l'identité systemd ne correspond pas à l'UID effectif du daemon"
        )


class SupervisorDaemon:
    """Own one Supervisor instance as the systemd MainPID for one generation.

    Worker creation defaults to the existing Popen containment backend.
    The per-worker systemd backend is opt-in and requires an explicit hard
    MemoryMax value in bytes; Windows remains on Popen/Job Object.
    """

    identity: SupervisorIdentity
    generation_id: str
    worker_backend_mode: str
    _shutdown_event: threading.Event
    _closed: bool
    _supervisor: Supervisor
    _server: UnixSupervisorRpcServer
    _dispatcher: SupervisorRpcDispatcher

    def __init__(
        self,
        generation_id: str,
        *,
        db: str | Path,
        workdir: str | Path,
        runtime_dir: str | Path | None = None,
        sample_ms: int = 100,
        mem_limit_mb: int | None = None,
        watch_deaths: bool = False,
        synchronous: str = "NORMAL",
        memory_budget_bytes: int | None = None,
        memory_max_heavy: int = 2,
        rpc_timeout: float = 5.0,
        worker_backend_mode: str = "popen",
        systemd_worker_memory_max_bytes: int | None = None,
    ) -> None:
        if not sys.platform.startswith("linux"):
            raise RuntimeError("SupervisorDaemon systemd est disponible uniquement sous Linux")

        identity = capture_current_supervisor_identity(generation_id)
        _require_current_owner_identity(identity, generation_id)
        if worker_backend_mode not in {"popen", "systemd"}:
            raise ValueError("worker_backend_mode doit être popen ou systemd")
        worker_backend = None
        if worker_backend_mode == "systemd":
            if (
                type(systemd_worker_memory_max_bytes) is not int
                or systemd_worker_memory_max_bytes <= 0
            ):
                raise ValueError(
                    "systemd_worker_memory_max_bytes doit être fourni explicitement en octets"
                )
            worker_backend = SystemdWorkerBackend(
                identity,
                memory_max_bytes=systemd_worker_memory_max_bytes,
            )
        elif systemd_worker_memory_max_bytes is not None:
            raise ValueError(
                "systemd_worker_memory_max_bytes est réservé au worker_backend systemd"
            )

        self.identity = identity
        self.generation_id = generation_id
        self.worker_backend_mode = worker_backend_mode
        self._shutdown_event = threading.Event()
        self._closed = False

        supervisor = Supervisor(
            Path(db),
            Path(workdir),
            sample_ms=sample_ms,
            mem_limit_mb=mem_limit_mb,
            watch_deaths=watch_deaths,
            synchronous=synchronous,
            memory_budget_bytes=memory_budget_bytes,
            memory_max_heavy=memory_max_heavy,
            worker_backend=worker_backend,
            generation_id=identity.generation_id,
            supervisor_unit_name=identity.unit_name,
        )
        server: UnixSupervisorRpcServer | None = None
        dispatcher: SupervisorRpcDispatcher
        try:
            supervisor.start_monitor()
            server = UnixSupervisorRpcServer(
                generation_id,
                runtime_dir=runtime_dir,
                timeout=rpc_timeout,
            )
            dispatcher = SupervisorRpcDispatcher(
                supervisor,
                generation_id=generation_id,
            )
        except Exception:
            if server is not None:
                try:
                    server.close()
                except Exception:
                    _LOG.exception("Échec de fermeture du socket pendant le bootstrap")
            try:
                supervisor.close()
            except Exception:
                _LOG.exception("Échec du nettoyage Supervisor pendant le bootstrap")
            raise

        if server is None:
            raise RuntimeError("le serveur IPC Supervisor n'a pas été initialisé")
        self._supervisor = supervisor
        self._server = server
        self._dispatcher = dispatcher

    @property
    def socket_path(self) -> Path:
        """Return the generation-scoped control socket path."""
        return self._server.socket_path

    @property
    def shutdown_requested(self) -> bool:
        """True after a signal or an accepted shutdown RPC."""
        return self._shutdown_event.is_set() or self._dispatcher.shutdown_requested

    def request_shutdown(self) -> None:
        """Ask the main loop to stop and perform cleanup on its owning thread."""
        self._shutdown_event.set()

    def serve_forever(self) -> None:
        """Serve bounded RPC exchanges until shutdown, then close owned resources."""
        try:
            while not self.shutdown_requested:
                try:
                    self._server.serve_once(
                        self._dispatcher,
                        accept_timeout=_RPC_ACCEPT_POLL_TIMEOUT_SECONDS,
                    )
                except SupervisorIpcError as error:
                    if str(error) == _ACCEPT_TIMEOUT_MESSAGE:
                        continue
                    _LOG.warning(
                        "Connexion IPC Supervisor rejetée (%s)",
                        type(error).__name__,
                    )
                except SupervisorRpcProtocolError as error:
                    _LOG.warning(
                        "Requête RPC Supervisor rejetée (%s)",
                        type(error).__name__,
                    )
        finally:
            self.close()

    def close(self) -> None:
        """Close the socket first, then stop workers and the Supervisor monitor."""
        if self._closed:
            return
        self._closed = True
        self._shutdown_event.set()
        errors: list[Exception] = []
        try:
            self._server.close()
        except Exception as error:
            errors.append(error)
        try:
            self._supervisor.close()
        except Exception as error:
            errors.append(error)
        if errors:
            raise RuntimeError(
                f"fermeture incomplète du daemon Supervisor : {len(errors)} erreur(s)"
            ) from errors[0]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Daemon Supervisor T-008, propriétaire d'une génération systemd."
    )
    parser.add_argument("--generation-id", required=True)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--runtime-dir", type=Path)
    parser.add_argument("--sample-ms", type=int, default=100)
    parser.add_argument("--mem-limit-mb", type=int)
    parser.add_argument("--watch-deaths", action="store_true")
    parser.add_argument("--synchronous", default="NORMAL")
    parser.add_argument("--memory-budget-bytes", type=int)
    parser.add_argument("--memory-max-heavy", type=int, default=2)
    parser.add_argument(
        "--worker-backend",
        choices=("popen", "systemd"),
        default="popen",
        help="popen par défaut ; systemd exige --systemd-worker-memory-max-bytes",
    )
    parser.add_argument("--systemd-worker-memory-max-bytes", type=int)
    parser.add_argument("--rpc-timeout", type=float, default=5.0)
    parser.add_argument(
        "--log-level",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        default="INFO",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Start the daemon in the foreground; systemd must own this process."""
    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    daemon: SupervisorDaemon | None = None
    try:
        daemon = SupervisorDaemon(
            args.generation_id,
            db=args.db,
            workdir=args.workdir,
            runtime_dir=args.runtime_dir,
            sample_ms=args.sample_ms,
            mem_limit_mb=args.mem_limit_mb,
            watch_deaths=args.watch_deaths,
            synchronous=args.synchronous,
            memory_budget_bytes=args.memory_budget_bytes,
            memory_max_heavy=args.memory_max_heavy,
            rpc_timeout=args.rpc_timeout,
            worker_backend_mode=args.worker_backend,
            systemd_worker_memory_max_bytes=args.systemd_worker_memory_max_bytes,
        )

        def request_stop(_signum: int, _frame: Any) -> None:
            if daemon is not None:
                daemon.request_shutdown()

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        daemon.serve_forever()
        return 0
    except Exception:
        _LOG.exception("Arrêt du daemon Supervisor après une erreur")
        if daemon is not None:
            try:
                daemon.close()
            except Exception:
                _LOG.exception("Échec du nettoyage du daemon Supervisor")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
