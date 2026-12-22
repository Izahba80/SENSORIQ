"""Bridge between generation-bound readiness frames and systemd cgroup ownership."""

from __future__ import annotations

from typing import Protocol

from benchmarks.s2_executions.readiness import (
    ReadinessMessage,
    ReadinessProtocolError,
    decode_message_from_peer,
)
from benchmarks.s2_executions.readiness_transport import ReadinessFrame


class SystemdReadinessLifecycle(Protocol):
    """Minimal lifecycle surface required to authenticate a systemd worker."""

    unit_name: str

    @property
    def pid(self) -> int: ...

    def alive(self) -> bool: ...

    def contains(self, pid: int) -> bool: ...


def authenticate_systemd_readiness(
    frame: ReadinessFrame,
    *,
    expected_generation_id: str,
    expected_worker_uuid: str,
    expected_instance_id: str,
    expected_token: str,
    expected_worker_unit: str,
    lifecycle: SystemdReadinessLifecycle,
) -> ReadinessMessage:
    """Require generation, worker UUID, token, kernel PID, unit and cgroup to agree.

    This is an explicit adapter; the production Supervisor does not call it yet.
    """
    message = decode_message_from_peer(
        frame.payload,
        peer_pid=frame.peer.pid,
        expected_generation_id=expected_generation_id,
        expected_worker_uuid=expected_worker_uuid,
        expected_instance_id=expected_instance_id,
        expected_token=expected_token,
        expected_worker_unit=expected_worker_unit,
    )
    if lifecycle.unit_name != expected_worker_unit:
        raise ReadinessProtocolError("unité du lifecycle différente de l'unité attendue")
    if not lifecycle.alive():
        raise ReadinessProtocolError("unité systemd worker inactive pendant readiness")
    if lifecycle.pid != frame.peer.pid:
        raise ReadinessProtocolError("PID du pair différent du MainPID systemd")
    if not lifecycle.contains(frame.peer.pid):
        raise ReadinessProtocolError("PID du pair absent du cgroup systemd worker")
    return message
