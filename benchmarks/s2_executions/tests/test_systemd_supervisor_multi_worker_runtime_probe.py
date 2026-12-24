# ruff: noqa: S101
from __future__ import annotations

import pytest
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.supervisor_rpc import JsonValue
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    worker_identity,
)

GENERATION_ID = "a" * 32
SUPERVISOR_UNIT = f"sensoriq-supervisor-{GENERATION_ID}.service"
WORKER_UUID = "b" * 32


def _dto() -> dict[str, JsonValue]:
    return {
        "generation_id": GENERATION_ID,
        "supervisor_unit_name": SUPERVISOR_UNIT,
        "worker_uuid": WORKER_UUID,
        "worker_label": "runtime-probe",
        "unit_name": worker_unit_name(GENERATION_ID, WORKER_UUID),
        "main_pid": 12345,
        "control_group": f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "pid": 12345,
        "returncode": None,
        "alive": True,
        "memory_source": "cgroup_memory_current",
    }


def test_worker_identity_accepts_a_complete_generation_bound_dto() -> None:
    identity = worker_identity(
        _dto(),
        generation_id=GENERATION_ID,
        supervisor_unit=SUPERVISOR_UNIT,
    )

    assert identity == (
        WORKER_UUID,
        12345,
        worker_unit_name(GENERATION_ID, WORKER_UUID),
        f"/user.slice/sensoriq-worker-{GENERATION_ID}-{WORKER_UUID}.service",
        "cgroup_memory_current",
    )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("generation_id", "c" * 32, "autre génération"),
        ("supervisor_unit_name", "sensoriq-supervisor-other.service", "autre unité"),
        ("unit_name", "sensoriq-worker-wrong.service", "unité systemd inattendue"),
        ("main_pid", 54321, "MainPID"),
        ("control_group", "/user.slice/../outside", "ControlGroup"),
        ("alive", False, "worker vivant"),
        ("memory_source", "process_tree_rss", "source mémoire"),
    ],
)
def test_worker_identity_rejects_inconsistent_dto_fields(
    field: str,
    value: JsonValue,
    message: str,
) -> None:
    payload = _dto()
    payload[field] = value

    with pytest.raises(RuntimeError, match=message):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )


def test_worker_identity_rejects_malformed_worker_uuid() -> None:
    payload = _dto()
    payload["worker_uuid"] = "not-a-uuid"

    with pytest.raises(RuntimeError, match="UUID worker"):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )


def test_worker_identity_rejects_bool_as_worker_pid() -> None:
    payload = _dto()
    payload["pid"] = True
    payload["main_pid"] = True

    with pytest.raises(RuntimeError, match="PID worker"):
        worker_identity(
            payload,
            generation_id=GENERATION_ID,
            supervisor_unit=SUPERVISOR_UNIT,
        )
