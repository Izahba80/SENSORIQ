"""Tests for the real CLI daemon-crash recovery runtime probe."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from benchmarks.s2_executions.systemd_supervisor_crash_recovery_runtime_probe import (
    _parse_cli_payload,
    _require_record,
)

from sensoriq.execution.generation_state import GenerationStateStore


def test_parse_cli_payload_accepts_only_json_objects() -> None:
    result = subprocess.CompletedProcess(["sensoriq"], 0, '{"phase":"running"}', "")
    assert _parse_cli_payload(result) == {"phase": "running"}


@pytest.mark.parametrize("stdout", ["", "not-json", "[]", "null"])
def test_parse_cli_payload_rejects_invalid_or_non_object_output(stdout: str) -> None:
    result = subprocess.CompletedProcess(["sensoriq"], 2, stdout, "diagnostic")
    with pytest.raises(RuntimeError, match=r"JSON CLI|objet"):
        _parse_cli_payload(result)


def test_require_record_checks_generation_phase_and_identity(tmp_path: Path) -> None:
    generation_id = "a" * 32
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    state_path = tmp_path / "state" / "supervisor.sqlite3"
    store = GenerationStateStore(state_path)
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    store.reserve_start(
        generation_id,
        runtime_dir=runtime_dir,
        database_path=tmp_path / "execution.sqlite",
        workdir=tmp_path / "work",
    )
    store.mark_running(generation_id, main_pid=12345, control_group=control_group)

    record = _require_record(
        store,
        generation_id=generation_id,
        phase="running",
        main_pid=12345,
        control_group=control_group,
    )
    assert record.phase == "running"

    with pytest.raises(RuntimeError, match="MainPID"):
        _require_record(
            store,
            generation_id=generation_id,
            phase="running",
            main_pid=54321,
            control_group=control_group,
        )
    with pytest.raises(RuntimeError, match="phase persistée"):
        _require_record(store, generation_id=generation_id, phase="stopped")
