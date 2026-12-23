# ruff: noqa: S101
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from benchmarks.s2_executions.systemd_supervisor_runtime_probe import (
    UnitState,
    _cgroup_directory,
    _count_cgroup_processes,
    _parse_proc_stat,
    _parse_unit_properties,
    _process_cgroup,
    _require_unit_exit_state,
    _verify_worker_log_stdio,
)


def test_parse_unit_properties_is_order_independent() -> None:
    values = _parse_unit_properties(
        "ControlGroup=/user.slice/sensoriq.service\n"
        "MainPID=123\n"
        "SubState=running\n"
        "ActiveState=active\n"
        "Result=success\n"
        "ExecMainCode=0\n"
        "ExecMainStatus=0\n"
    )

    assert values == {
        "ControlGroup": "/user.slice/sensoriq.service",
        "MainPID": "123",
        "SubState": "running",
        "ActiveState": "active",
        "Result": "success",
        "ExecMainCode": "0",
        "ExecMainStatus": "0",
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
    with pytest.raises(ValueError, match=r"invalide|absentes"):
        _parse_unit_properties(payload)


def test_parse_unit_properties_accepts_core_state_without_exit_metadata() -> None:
    values = _parse_unit_properties(
        "ActiveState=inactive\n"
        "SubState=dead\n"
        "MainPID=0\n"
        "ControlGroup=\n"
    )

    assert values == {
        "ActiveState": "inactive",
        "SubState": "dead",
        "MainPID": "0",
        "ControlGroup": "",
    }


@pytest.mark.parametrize(
    ("state", "expected_result", "expected_code", "expected_status"),
    [
        (UnitState("inactive", "dead", 0, "", "success", 1, 0), "success", 1, 0),
        (UnitState("failed", "failed", 0, "", "signal", 2, 9), "signal", 2, 9),
    ],
)
def test_require_unit_exit_state_accepts_expected_normal_and_signal_exits(
    state: UnitState,
    expected_result: str,
    expected_code: int,
    expected_status: int,
) -> None:
    _require_unit_exit_state(
        state,
        scenario="test",
        expected_result=expected_result,
        expected_exec_main_code=expected_code,
        expected_exec_main_status=expected_status,
    )


@pytest.mark.parametrize(
    ("state", "expected_result", "expected_code", "expected_status"),
    [
        (UnitState("failed", "failed", 0, "", "exit-code", 1, 1), "success", 1, 0),
        (UnitState("failed", "failed", 0, "", "signal", 2, 15), "signal", 2, 9),
    ],
)
def test_require_unit_exit_state_rejects_unexpected_exit_metadata(
    state: UnitState,
    expected_result: str,
    expected_code: int,
    expected_status: int,
) -> None:
    with pytest.raises(RuntimeError, match="code de sortie inattendu"):
        _require_unit_exit_state(
            state,
            scenario="test",
            expected_result=expected_result,
            expected_exec_main_code=expected_code,
            expected_exec_main_status=expected_status,
        )


def test_require_unit_exit_state_rejects_missing_systemd_metadata() -> None:
    state = UnitState("inactive", "dead", 0, "", None, None, None)

    with pytest.raises(RuntimeError, match="métadonnées de sortie systemd indisponibles"):
        _require_unit_exit_state(
            state,
            scenario="test",
            expected_result="success",
            expected_exec_main_code=1,
            expected_exec_main_status=0,
        )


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


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="fdinfo /proc propre à Linux")
def test_verify_worker_log_stdio_accepts_private_append_descriptors(tmp_path: Path) -> None:
    worker_pid = 12345
    log_path = tmp_path / "worker.log"
    log_path.touch(mode=0o600)
    log_path.chmod(0o600)
    proc_root = tmp_path / "proc"
    fd_dir = proc_root / str(worker_pid) / "fd"
    fdinfo_dir = proc_root / str(worker_pid) / "fdinfo"
    fd_dir.mkdir(parents=True)
    fdinfo_dir.mkdir(parents=True)

    for descriptor in (1, 2):
        os.link(log_path, fd_dir / str(descriptor))
        (fdinfo_dir / str(descriptor)).write_text(
            f"pos:\t0\nflags:\t{0o102001:o}\n",
            encoding="ascii",
        )

    _verify_worker_log_stdio(proc_root=proc_root, worker_pid=worker_pid, log_path=log_path)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="fdinfo /proc propre à Linux")
@pytest.mark.parametrize(
    ("wrong_descriptor", "flags", "message"),
    [
        (1, 0o102001, "fd 1 du worker ne pointe pas vers son log_path"),
        (None, 0o100001, "fd 2 du worker n'est pas ouvert en append"),
        (None, 0o102000, "fd 2 du worker n'est pas ouvert en écriture"),
    ],
)
def test_verify_worker_log_stdio_rejects_wrong_target_or_flags(
    tmp_path: Path,
    wrong_descriptor: int | None,
    flags: int,
    message: str,
) -> None:
    worker_pid = 12345
    log_path = tmp_path / "worker.log"
    log_path.touch(mode=0o600)
    log_path.chmod(0o600)
    proc_root = tmp_path / "proc"
    fd_dir = proc_root / str(worker_pid) / "fd"
    fdinfo_dir = proc_root / str(worker_pid) / "fdinfo"
    fd_dir.mkdir(parents=True)
    fdinfo_dir.mkdir(parents=True)

    for descriptor in (1, 2):
        target = log_path
        if descriptor == wrong_descriptor:
            target = tmp_path / f"other-{descriptor}.log"
            target.touch(mode=0o600)
        os.link(target, fd_dir / str(descriptor))
        descriptor_flags = flags if descriptor == 2 else 0o102001
        (fdinfo_dir / str(descriptor)).write_text(
            f"pos:\t0\nflags:\t{descriptor_flags:o}\n",
            encoding="ascii",
        )

    with pytest.raises(RuntimeError, match=message):
        _verify_worker_log_stdio(proc_root=proc_root, worker_pid=worker_pid, log_path=log_path)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="fdinfo /proc propre à Linux")
def test_verify_worker_log_stdio_rejects_non_private_log(tmp_path: Path) -> None:
    worker_pid = 12345
    log_path = tmp_path / "worker.log"
    log_path.touch(mode=0o644)
    log_path.chmod(0o644)

    with pytest.raises(RuntimeError, match="permissions différentes de 0600"):
        _verify_worker_log_stdio(
            proc_root=tmp_path / "proc",
            worker_pid=worker_pid,
            log_path=log_path,
        )
