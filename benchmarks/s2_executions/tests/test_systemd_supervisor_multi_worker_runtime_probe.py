# ruff: noqa: S101
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.supervisor_rpc import JsonValue
from benchmarks.s2_executions.systemd_supervisor_multi_worker_probe_utils import (
    stop_unit_and_wait,
    unit_is_unloaded_and_cgroup_absent,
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



def test_unloaded_unit_is_accepted_only_when_its_cgroup_directory_is_absent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    monkeypatch.setattr(
        runtime_probe,
        "_run",
        lambda arguments, **_kwargs: subprocess.CompletedProcess(
            arguments, 0, "LoadState=not-found\n", ""
        ),
    )
    control_group = "/user.slice/sensoriq-worker-test.service"
    assert unit_is_unloaded_and_cgroup_absent(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group=control_group,
        cgroup_root=tmp_path,
    )

    cgroup_directory = runtime_probe._cgroup_directory(tmp_path, control_group)
    cgroup_directory.mkdir(parents=True)
    assert not unit_is_unloaded_and_cgroup_absent(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group=control_group,
        cgroup_root=tmp_path,
    )


def test_cleanup_does_not_stop_an_already_unloaded_unit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    calls: list[list[str]] = []

    def fake_run(arguments: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(arguments))
        return subprocess.CompletedProcess(arguments, 0, "LoadState=not-found\n", "")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    stop_unit_and_wait(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        expected_control_group="/user.slice/sensoriq-worker-test.service",
        cgroup_root=tmp_path,
        stop_timeout=2.0,
        wait_timeout=2.0,
    )

    assert len(calls) == 1
    assert "--property=LoadState" in calls[0]
    assert "stop" not in calls[0]


def test_cleanup_fails_closed_when_unloaded_unit_still_has_a_cgroup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe

    calls: list[list[str]] = []

    def fake_run(arguments: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(arguments))
        if "--property=LoadState" in arguments:
            return subprocess.CompletedProcess(arguments, 0, "LoadState=not-found\n", "")
        return subprocess.CompletedProcess(arguments, 1, "", "Unit not loaded")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    control_group = "/user.slice/sensoriq-worker-test.service"
    runtime_probe._cgroup_directory(tmp_path, control_group).mkdir(parents=True)

    with pytest.raises(RuntimeError, match="Unit not loaded"):
        stop_unit_and_wait(
            systemctl="systemctl",
            unit_name="sensoriq-worker-test.service",
            expected_control_group=control_group,
            cgroup_root=tmp_path,
            stop_timeout=2.0,
            wait_timeout=2.0,
        )

    assert any("stop" in call for call in calls)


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
