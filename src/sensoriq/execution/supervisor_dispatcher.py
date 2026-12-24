"""Generation-scoped RPC command dispatcher for a persistent Supervisor instance."""

from __future__ import annotations

import copy
import logging
import threading
from dataclasses import dataclass
from typing import cast

from sensoriq.execution.lifecycle import WorkerExitStatusUnavailableError
from sensoriq.execution.supervisor import Supervisor, WorkerHandle
from sensoriq.execution.supervisor_ipc import (
    PeerCredentials,
    SupervisorRpcCommandError,
)
from sensoriq.execution.supervisor_rpc import (
    JsonValue,
    SupervisorRpcProtocolError,
    SupervisorRpcRequest,
    SupervisorRpcResponse,
    decode_request,
    encode_request,
    encode_response,
)

_LOG = logging.getLogger("sensoriq.supervisor_dispatcher")


@dataclass(frozen=True, slots=True)
class _SpawnRecord:
    """Immutable result/error retained to prevent duplicate process creation."""

    fingerprint: bytes
    result: dict[str, JsonValue] | None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False


class SupervisorRpcDispatcher:
    """Map validated RPC operations onto one in-memory Supervisor instance.

    Successful and failed spawn requests are retained for the whole generation.
    The bounded cache fails closed when full; entries are never evicted, because
    eviction could turn a late client retry into a second worker process.
    """

    def __init__(
        self,
        supervisor: Supervisor,
        *,
        generation_id: str,
        max_spawn_requests: int = 4096,
    ) -> None:
        if not isinstance(generation_id, str) or len(generation_id) != 32:
            raise ValueError("generation_id invalide")
        if any(character not in "0123456789abcdef" for character in generation_id):
            raise ValueError("generation_id invalide")
        if type(max_spawn_requests) is not int or max_spawn_requests <= 0:
            raise ValueError("max_spawn_requests doit être un entier strictement positif")
        self._supervisor = supervisor
        self._generation_id = generation_id
        self._max_spawn_requests = max_spawn_requests
        self._spawn_records: dict[str, _SpawnRecord] = {}
        self._shutdown_requested = threading.Event()
        self._lock = threading.RLock()

    @property
    def generation_id(self) -> str:
        return self._generation_id

    @property
    def shutdown_requested(self) -> bool:
        """True after a shutdown command has been accepted."""
        return self._shutdown_requested.is_set()

    @property
    def spawn_request_count(self) -> int:
        """Number of idempotency keys retained for this generation."""
        with self._lock:
            return len(self._spawn_records)

    def __call__(
        self,
        request: SupervisorRpcRequest,
        _peer: PeerCredentials,
    ) -> JsonValue:
        """Execute one RPC operation; the IPC server has already checked peer UID."""
        with self._lock:
            normalized, fingerprint = self._normalize_request(request)
            if normalized.operation == "spawn_worker":
                return self._spawn_worker(normalized, fingerprint)
            return self._dispatch_non_spawn(normalized)

    def _normalize_request(
        self,
        request: SupervisorRpcRequest,
    ) -> tuple[SupervisorRpcRequest, bytes]:
        try:
            fingerprint = encode_request(request)
            normalized = decode_request(
                fingerprint,
                expected_generation_id=self._generation_id,
            )
        except SupervisorRpcProtocolError as error:
            raise SupervisorRpcCommandError(
                "rpc.invalid_request",
                "Requête RPC invalide pour cette génération",
                retryable=False,
            ) from error
        return normalized, fingerprint

    def _spawn_worker(
        self,
        request: SupervisorRpcRequest,
        fingerprint: bytes,
    ) -> dict[str, JsonValue]:
        existing = self._spawn_records.get(request.request_id)
        if existing is not None:
            if existing.fingerprint != fingerprint:
                raise SupervisorRpcCommandError(
                    "rpc.request_id_conflict",
                    "request_id déjà utilisé avec une autre commande",
                    retryable=False,
                )
            if existing.error_code is not None:
                raise SupervisorRpcCommandError(
                    existing.error_code,
                    existing.error_message or "Échec du démarrage du worker",
                    retryable=existing.retryable,
                )
            if existing.result is None:
                raise SupervisorRpcCommandError(
                    "rpc.idempotency_state_invalid",
                    "Résultat idempotent du démarrage indisponible",
                    retryable=False,
                )
            return copy.deepcopy(existing.result)

        if len(self._spawn_records) >= self._max_spawn_requests:
            raise SupervisorRpcCommandError(
                "rpc.idempotency_capacity",
                "Capacité d'idempotence atteinte pour cette génération",
                retryable=False,
            )

        arguments = request.arguments
        try:
            handle = self._supervisor.spawn(
                cast(str, arguments["worker_label"]),
                max_jobs=cast(int, arguments.get("max_jobs", 1)),
                idle_exit=cast(float, arguments.get("idle_exit", 2.0)),
                admission_timeout_s=cast(
                    float,
                    arguments.get("admission_timeout_s", 300.0),
                ),
                heartbeat_s=cast(float, arguments.get("heartbeat_s", 0.5)),
                cancel_poll_ms=cast(int, arguments.get("cancel_poll_ms", 100)),
                poll_ms=cast(int, arguments.get("poll_ms", 20)),
                preimport=cast(str, arguments.get("preimport", "")),
                os_limit_mb=cast(int, arguments.get("os_limit_mb", 0)),
                os_mechanism=cast(str, arguments.get("os_mechanism", "none")),
                die_with_parent=cast(bool, arguments.get("die_with_parent", True)),
            )
            result = self._worker_snapshot(handle)
            # Validate JSON before caching. If serialization fails, the spawn still
            # happened, so cache a permanent failure rather than allowing a retry.
            encode_response(
                SupervisorRpcResponse(
                    self._generation_id,
                    request.request_id,
                    result=result,
                )
            )
        except Exception as error:
            _LOG.exception(
                "Échec interne du démarrage worker (generation_id=%s, request_id=%s)",
                self._generation_id,
                request.request_id,
            )
            record = _SpawnRecord(
                fingerprint=fingerprint,
                result=None,
                error_code="worker.spawn_failed",
                error_message="Impossible de démarrer le worker demandé",
                retryable=False,
            )
            self._spawn_records[request.request_id] = record
            raise SupervisorRpcCommandError(
                "worker.spawn_failed",
                "Impossible de démarrer le worker demandé",
                retryable=False,
            ) from error

        self._spawn_records[request.request_id] = _SpawnRecord(
            fingerprint=fingerprint,
            result=copy.deepcopy(result),
        )
        return result

    def _worker_snapshot(self, handle: WorkerHandle) -> dict[str, JsonValue]:
        lifecycle = handle.lifecycle
        if handle.generation_id not in {None, self._generation_id}:
            raise SupervisorRpcCommandError(
                "worker.generation_mismatch",
                "Le worker appartient à une autre génération",
                retryable=False,
            )
        try:
            returncode = lifecycle.returncode
        except WorkerExitStatusUnavailableError:
            # A transient systemd unit may already be unloaded after a verified stop.
            # WorkerHandle captured MainPID at creation; the exit code is then unknown.
            returncode = None
        return {
            "generation_id": self._generation_id,
            "supervisor_unit_name": handle.supervisor_unit_name,
            "worker_uuid": handle.worker_id,
            "worker_label": handle.worker_label,
            "unit_name": handle.unit_name,
            "main_pid": handle.main_pid,
            "control_group": handle.control_group,
            "pid": handle.main_pid,
            "returncode": returncode,
            "alive": handle.alive(),
            "spawned_at": handle.spawned_at,
            "peak_rss_mb": handle.peak_rss_mb,
            "peak_memory_mb": handle.peak_memory_mb,
            "memory_source": handle.memory_usage_source,
            "killed": handle.killed,
            "pool_slot": handle.pool_slot,
        }

    def _find_worker(self, worker_uuid: str) -> WorkerHandle:
        matches = [handle for handle in self._supervisor.handles if handle.worker_id == worker_uuid]
        if not matches:
            raise SupervisorRpcCommandError(
                "worker.not_found",
                "Worker inconnu dans cette génération",
                retryable=False,
            )
        if len(matches) != 1:
            raise SupervisorRpcCommandError(
                "worker.identity_ambiguous",
                "Identité worker ambiguë dans le superviseur",
                retryable=False,
            )
        return matches[0]

    def _dispatch_non_spawn(self, request: SupervisorRpcRequest) -> JsonValue:
        operation = request.operation
        arguments = request.arguments

        if operation == "ping":
            return {"ok": True, "generation_id": self._generation_id}

        if operation == "status":
            alive_count = sum(handle.alive() for handle in self._supervisor.handles)
            return {
                "generation_id": self._generation_id,
                "worker_count": len(self._supervisor.handles),
                "alive_worker_count": alive_count,
                "monitor_failed": self._supervisor.monitor_error is not None,
                "shutdown_requested": self.shutdown_requested,
            }

        if operation == "list_workers":
            return {
                "generation_id": self._generation_id,
                "workers": [self._worker_snapshot(handle) for handle in self._supervisor.handles],
            }

        if operation == "kill_worker":
            worker_uuid = cast(str, arguments["worker_uuid"])
            reason = cast(str, arguments.get("reason", "remote"))
            handle = self._find_worker(worker_uuid)
            try:
                self._supervisor.kill(handle, reason=reason)
            except Exception as error:
                raise SupervisorRpcCommandError(
                    "worker.stop_failed",
                    "Arrêt du worker non confirmé",
                    retryable=True,
                ) from error
            return self._worker_snapshot(handle)

        if operation == "wait_all":
            timeout_s = cast(float, arguments["timeout_s"])
            try:
                completed = self._supervisor.wait_all(timeout_s)
            except Exception as error:
                raise SupervisorRpcCommandError(
                    "supervisor.wait_failed",
                    "Attente des workers impossible",
                    retryable=True,
                ) from error
            return {"completed": completed, "timeout_s": timeout_s}

        if operation == "stats":
            handle = self._find_worker(cast(str, arguments["worker_uuid"]))
            try:
                stats = self._supervisor.stats(handle)
                result: JsonValue = cast(JsonValue, stats)
                encode_response(
                    SupervisorRpcResponse(
                        self._generation_id,
                        request.request_id,
                        result=result,
                    )
                )
                return result
            except Exception as error:
                raise SupervisorRpcCommandError(
                    "worker.stats_unavailable",
                    "Statistiques du worker indisponibles",
                    retryable=False,
                ) from error

        if operation == "shutdown":
            self._shutdown_requested.set()
            return {"accepted": True, "generation_id": self._generation_id}

        raise SupervisorRpcCommandError(
            "rpc.operation_not_supported",
            "Opération RPC non prise en charge par le dispatcher",
            retryable=False,
        )
