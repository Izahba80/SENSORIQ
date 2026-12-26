"""Tests for generation-bound systemd cgroup-backed readiness authentication."""

# ruff: noqa: S101

from __future__ import annotations

import pytest
from benchmarks.s2_executions.readiness import (
    ReadinessMessage,
    ReadinessProtocolError,
    encode_message,
)
from benchmarks.s2_executions.readiness_systemd import authenticate_systemd_readiness
from benchmarks.s2_executions.readiness_transport import PeerCredentials, ReadinessFrame
from benchmarks.s2_executions.supervisor_identity import worker_unit_name

GENERATION_ID = "a" * 32
WORKER_UUID = "b" * 32
UNIT = worker_unit_name(GENERATION_ID, WORKER_UUID)
_SAMPLE_CREDENTIAL = "readiness-test-credential"


class FakeLifecycle:
    def __init__(
        self,
        *,
        unit_name: str = UNIT,
        pid: int = 4242,
        active: bool = True,
        member: bool = True,
    ) -> None:
        self.unit_name = unit_name
        self._pid = pid
        self._active = active
        self._member = member

    @property
    def pid(self) -> int:
        return self._pid

    def alive(self) -> bool:
        return self._active

    def contains(self, pid: int) -> bool:
        return self._member and pid == self._pid


def frame(
    *,
    pid: int = 4242,
    generation_id: str = GENERATION_ID,
    worker_uuid: str = WORKER_UUID,
) -> ReadinessFrame:
    unit = worker_unit_name(generation_id, worker_uuid)
    payload = encode_message(
        ReadinessMessage(
            generation_id=generation_id,
            worker_uuid=worker_uuid,
            instance_id="attempt-1",
            token=_SAMPLE_CREDENTIAL,
            worker_pid=pid,
            worker_unit=unit,
        )
    )
    return ReadinessFrame(payload, PeerCredentials(pid=pid, uid=1000, gid=1000))


def authenticate(
    readiness_frame: ReadinessFrame,
    lifecycle: FakeLifecycle,
):
    return authenticate_systemd_readiness(
        readiness_frame,
        expected_generation_id=GENERATION_ID,
        expected_worker_uuid=WORKER_UUID,
        expected_instance_id="attempt-1",
        expected_token=_SAMPLE_CREDENTIAL,
        expected_worker_unit=UNIT,
        lifecycle=lifecycle,
    )


def test_accepts_only_matching_live_main_pid_in_worker_cgroup() -> None:
    result = authenticate(frame(), FakeLifecycle())
    assert result.worker_pid == 4242
    assert result.worker_unit == UNIT
    assert result.generation_id == GENERATION_ID
    assert result.worker_uuid == WORKER_UUID


@pytest.mark.parametrize(
    ("lifecycle", "message"),
    [
        (FakeLifecycle(unit_name="other.service"), "unité du lifecycle"),
        (FakeLifecycle(active=False), "inactive"),
        (FakeLifecycle(pid=4343), "MainPID"),
        (FakeLifecycle(member=False), "absent du cgroup"),
    ],
)
def test_rejects_worker_not_owned_by_expected_systemd_unit(
    lifecycle: FakeLifecycle,
    message: str,
) -> None:
    with pytest.raises(ReadinessProtocolError, match=message):
        authenticate(frame(), lifecycle)


@pytest.mark.parametrize(
    ("generation_id", "worker_uuid", "message"),
    [
        ("c" * 32, WORKER_UUID, "génération"),
        (GENERATION_ID, "d" * 32, "UUID worker"),
    ],
)
def test_rejects_readiness_from_another_generation_or_worker(
    generation_id: str,
    worker_uuid: str,
    message: str,
) -> None:
    with pytest.raises(ReadinessProtocolError, match=message):
        authenticate(frame(generation_id=generation_id, worker_uuid=worker_uuid), FakeLifecycle())


def test_rejects_kernel_peer_pid_that_differs_from_declared_pid() -> None:
    payload = encode_message(
        ReadinessMessage(
            generation_id=GENERATION_ID,
            worker_uuid=WORKER_UUID,
            instance_id="attempt-1",
            token=_SAMPLE_CREDENTIAL,
            worker_pid=4243,
            worker_unit=UNIT,
        )
    )
    readiness_frame = ReadinessFrame(
        payload,
        PeerCredentials(pid=4242, uid=1000, gid=1000),
    )
    with pytest.raises(ReadinessProtocolError, match="PID worker déclaré"):
        authenticate(readiness_frame, FakeLifecycle())
