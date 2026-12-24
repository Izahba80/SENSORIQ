# ruff: noqa: S101
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe import (
    _process_session_id,
    validate_descendant_identity,
)

from sensoriq.execution import tasks
from sensoriq.execution.tasks import TaskContext


def _context(tmp_path: Path) -> TaskContext:
    return TaskContext(
        attempt=1,
        progress=lambda _value: None,
        should_cancel=lambda: False,
        pause_heartbeat=lambda _paused: None,
        result_path=tmp_path / "result.json",
    )


@pytest.mark.skipif(os.name != "posix", reason="start_new_session exige POSIX")
def test_ignore_cancel_can_create_a_child_in_a_new_session(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launches: list[tuple[list[str], bool]] = []

    def fake_popen(arguments: list[str], *, start_new_session: bool) -> SimpleNamespace:
        launches.append((arguments, start_new_session))
        return SimpleNamespace(pid=43210)

    monkeypatch.setattr(tasks.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(tasks.time, "sleep", lambda _seconds: None)
    pid_file = tmp_path / "child-pids.json"

    tasks.ignore_cancel(
        {
            "spawn_child": True,
            "detach_child": True,
            "pid_file": str(pid_file),
            "seconds": 600,
        },
        _context(tmp_path),
    )

    assert len(launches) == 1
    assert launches[0][1] is True
    assert json.loads(pid_file.read_text(encoding="utf-8")) == {
        "worker": os.getpid(),
        "child": 43210,
    }


def test_ignore_cancel_rejects_detach_without_child(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="exige spawn_child"):
        tasks.ignore_cancel(
            {"detach_child": True, "seconds": 0},
            _context(tmp_path),
        )


def test_ignore_cancel_rejects_non_boolean_detach_flag(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="doit être un booléen"):
        tasks.ignore_cancel(
            {"spawn_child": True, "detach_child": "yes", "seconds": 0},
            _context(tmp_path),
        )


def test_validate_descendant_identity_accepts_a_new_session_in_same_cgroup() -> None:
    result = validate_descendant_identity(
        worker_pid=101,
        child_pid=202,
        worker_session_id=101,
        child_session_id=202,
        worker_cgroup="/user.slice/sensoriq-worker-test.service",
        child_cgroup="/user.slice/sensoriq-worker-test.service",
    )

    assert result["child_is_session_leader"] is True
    assert result["same_systemd_cgroup"] is True


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("child_session_id", 101, "nouvelle session"),
        ("child_cgroup", "/user.slice/other.service", "ne partage pas"),
        ("worker_cgroup", "", "ne partage pas"),
        ("child_pid", 101, "PID descendant"),
    ],
)
def test_validate_descendant_identity_rejects_invalid_relationships(
    field: str,
    value: int | str,
    message: str,
) -> None:
    values: dict[str, int | str] = {
        "worker_pid": 101,
        "child_pid": 202,
        "worker_session_id": 101,
        "child_session_id": 202,
        "worker_cgroup": "/user.slice/sensoriq-worker-test.service",
        "child_cgroup": "/user.slice/sensoriq-worker-test.service",
    }
    values[field] = value
    with pytest.raises(RuntimeError, match=message):
        validate_descendant_identity(
            worker_pid=int(values["worker_pid"]),
            child_pid=int(values["child_pid"]),
            worker_session_id=int(values["worker_session_id"]),
            child_session_id=int(values["child_session_id"]),
            worker_cgroup=str(values["worker_cgroup"]),
            child_cgroup=str(values["child_cgroup"]),
        )


def test_process_session_id_parses_comm_with_parentheses(tmp_path: Path) -> None:
    process_dir = tmp_path / "123"
    process_dir.mkdir()
    fields = ["S", "1", "123", "123", *["0"] * 19]
    (process_dir / "stat").write_text(
        f"123 (python (worker)) {' '.join(fields)}",
        encoding="ascii",
    )

    assert _process_session_id(tmp_path, 123) == 123
