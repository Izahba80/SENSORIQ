from __future__ import annotations

from pathlib import Path

from benchmarks.s2_executions.systemd_supervisor_runtime_probe import (
    _cgroup_directory,
    _count_cgroup_processes,
    _parse_proc_stat,
    _parse_unit_properties,
    _process_cgroup,
)

import pytest  # noqa: E402


# The repository intentionally uses pytest's assertion introspection in this test module.
# ruff: noqa: S101


def test_parse_unit_properties_is_order_independent() -> None:
    values = _parse_unit_properties(
        "ControlGroup=/user.slice/sensoriq.service\n"
        "MainPID=123\n"
        "SubState=running\n"
        "ActiveState=active\n"
    )

    assert values == {
        "ControlGroup": "/user.slice/sensoriq.service",
        "MainPID": "123",
        "SubState": "running",
        "ActiveState": "active",
    }


@pytest.mark.parametrize(
    "payload",
    [
        "ActiveState=active\nSubState=running\nMainPID=123\n",
        "ActiveState=active\nActiveState=failed\nSubState=running\nMainPID=123\nControlGroup=/x\n",
        "ActiveState=active\nSubState=running\nMainPID\nControlGroup=/x\n",
    ],
)
def test_parse_unit_properties_rejects_incomplete_or_ambiguous_output(
    payload: str,
) -> None:
    with pytest.raises(ValueError, match="invalide|absentes"):
        _parse_unit_properties(payload)


def test_cgroup_directory_rejects_path_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="ControlGroup"):
        _cgroup_directory(tmp_path, "/../../etc")


def test_cgroup_directory_stays_beneath_root(tmp_path: Path) -> None:
    expected = tmp_path / "user.slice" / "sensoriq.service"

    assert _cgroup_directory(tmp_path, "/user.slice/sensoriq.service") == expected


def test_count_cgroup_processes_includes_nested_cgroups(tmp_path: Path) -> None:
    root = tmp_path / "sensoriq.service"
    child = root / "worker"
    child.mkdir(parents=True)
    (root / "cgroup.procs").write_text("101\n", encoding="ascii")
    (child / "cgroup.procs").write_text("102\n103\n", encoding="ascii")

    assert _count_cgroup_processes(root) == 3


def test_count_cgroup_processes_fails_closed_on_invalid_pid(tmp_path: Path) -> None:
    root = tmp_path / "sensoriq.service"
    root.mkdir()
    (root / "cgroup.procs").write_text("not-a-pid\n", encoding="ascii")

    assert _count_cgroup_processes(root) is None


def test_parse_proc_stat_handles_parentheses_in_process_name() -> None:
    payload = "123 (python worker ) probe) S " + " ".join(["0"] * 18 + ["456"])

    assert _parse_proc_stat(payload) == ("S", 456)


def test_process_cgroup_requires_one_unified_entry(tmp_path: Path) -> None:
    process = tmp_path / "123"
    process.mkdir()
    (process / "cgroup").write_text(
        "0::/user.slice/sensoriq.service\n",
        encoding="utf-8",
    )

    assert _process_cgroup(tmp_path, 123) == "/user.slice/sensoriq.service"
