# ruff: noqa: S101
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from benchmarks.s2_executions.systemd_supervisor_worker_descendant_runtime_probe import (
    _process_parent_pid,
    _process_session_id,
    validate_descendant_identity,
    validate_descendant_tree_identity,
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


@pytest.mark.skipif(os.name != "posix", reason="start_new_session exige POSIX")
def test_ignore_cancel_can_spawn_two_branches_with_detached_leaves(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    launches: list[tuple[list[str], bool]] = []

    def fake_popen(arguments: list[str], *, start_new_session: bool) -> SimpleNamespace:
        launches.append((arguments, start_new_session))
        return SimpleNamespace(pid=43210 + len(launches))

    monkeypatch.setattr(tasks.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(tasks.time, "sleep", lambda _seconds: None)
    pid_file = tmp_path / "tree-pids.json"

    tasks.ignore_cancel(
        {
            "spawn_child": True,
            "detach_child": True,
            "spawn_descendant_tree": True,
            "pid_file": str(pid_file),
            "seconds": 600,
        },
        _context(tmp_path),
    )

    assert len(launches) == 2
    assert all(start_new_session for _arguments, start_new_session in launches)
    assert json.loads(pid_file.read_text(encoding="utf-8")) == {
        "worker": os.getpid(),
        "child": None,
        "branches": [43211, 43212],
    }


def test_ignore_cancel_rejects_tree_without_detached_child(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="detach_child=true"):
        tasks.ignore_cancel(
            {"spawn_child": True, "spawn_descendant_tree": True, "seconds": 0},
            _context(tmp_path),
        )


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
    assert _process_parent_pid(tmp_path, 123) == 1


def _valid_descendant_tree() -> list[dict[str, object]]:
    cgroup = "/user.slice/sensoriq-worker-test.service"
    return [
        {
            "role": "branch",
            "pid": 202,
            "parent_pid": 101,
            "session_id": 202,
            "control_group": cgroup,
        },
        {
            "role": "leaf",
            "pid": 303,
            "parent_pid": 202,
            "session_id": 303,
            "control_group": cgroup,
        },
        {
            "role": "branch",
            "pid": 404,
            "parent_pid": 101,
            "session_id": 404,
            "control_group": cgroup,
        },
        {
            "role": "leaf",
            "pid": 505,
            "parent_pid": 404,
            "session_id": 505,
            "control_group": cgroup,
        },
    ]


def test_validate_descendant_tree_accepts_nested_detached_sessions() -> None:
    result = validate_descendant_tree_identity(
        worker_pid=101,
        worker_session_id=101,
        worker_cgroup="/user.slice/sensoriq-worker-test.service",
        descendants=_valid_descendant_tree(),
    )

    assert len(result) == 4
    assert [item["role"] for item in result] == ["branch", "leaf", "branch", "leaf"]
    assert all(item["is_session_leader"] is True for item in result)
    assert all(item["same_systemd_cgroup"] is True for item in result)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("duplicate", "PID descendant invalide ou dupliqué"),
        ("parent", "parent non observé"),
        ("session", "leader de sa session POSIX"),
        ("cgroup", "ne partage pas le cgroup"),
        ("count", "deux branches et deux feuilles"),
    ],
)
def test_validate_descendant_tree_rejects_invalid_process_relationships(
    mutation: str,
    message: str,
) -> None:
    descendants = _valid_descendant_tree()
    if mutation == "duplicate":
        descendants[1]["pid"] = 202
    elif mutation == "parent":
        descendants[1]["parent_pid"] = 999
    elif mutation == "session":
        descendants[1]["session_id"] = 202
    elif mutation == "cgroup":
        descendants[1]["control_group"] = "/user.slice/other.service"
    elif mutation == "count":
        descendants.pop()

    with pytest.raises(RuntimeError, match=message):
        validate_descendant_tree_identity(
            worker_pid=101,
            worker_session_id=101,
            worker_cgroup="/user.slice/sensoriq-worker-test.service",
            descendants=descendants,
        )
