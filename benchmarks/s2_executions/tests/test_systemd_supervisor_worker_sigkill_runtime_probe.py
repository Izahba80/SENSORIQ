"""Tests for the real-Supervisor worker SIGKILL runtime probe."""

# ruff: noqa: S101

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from benchmarks.s2_executions import systemd_supervisor_multi_worker_probe_utils as probe_utils
from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions import (
    systemd_supervisor_worker_sigkill_runtime_probe as sigkill_probe,
)
from benchmarks.s2_executions.systemd_supervisor_worker_sigkill_runtime_probe import (
    validate_worker_sigkill_cleanup,
)


def _failed_worker_unit(
    *,
    active_state: str = "failed",
    main_pid: int = 0,
    result: str = "signal",
    exec_main_code: int = 2,
    exec_main_status: int = 9,
) -> runtime_probe.UnitState:
    return runtime_probe.UnitState(
        active_state=active_state,
        sub_state="failed",
        main_pid=main_pid,
        control_group="",
        result=result,
        exec_main_code=exec_main_code,
        exec_main_status=exec_main_status,
    )


def _gone_descendants() -> list[dict[str, object]]:
    return [
        {"role": "branch", "pid": 201, "gone": True},
        {"role": "leaf", "pid": 202, "gone": True},
        {"role": "branch", "pid": 203, "gone": True},
        {"role": "leaf", "pid": 204, "gone": True},
    ]


def test_validate_worker_sigkill_cleanup_accepts_signal_and_empty_cgroup() -> None:
    result = validate_worker_sigkill_cleanup(
        worker_unit=_failed_worker_unit(),
        worker_gone=True,
        descendant_exit_results=_gone_descendants(),
        worker_cgroup_processes=0,
    )

    assert result == {
        "worker_gone": True,
        "all_detached_descendants_gone": True,
        "worker_cgroup_empty": True,
    }


@pytest.mark.parametrize(
    ("unit", "message"),
    [
        (_failed_worker_unit(result="success"), "Result"),
        (_failed_worker_unit(exec_main_code=1), "ExecMainCode"),
        (_failed_worker_unit(exec_main_status=15), "ExecMainStatus"),
        (_failed_worker_unit(active_state="active"), "unité worker"),
        (_failed_worker_unit(main_pid=12345), "unité worker"),
    ],
)
def test_validate_worker_sigkill_cleanup_rejects_unexpected_unit_exit(
    unit: runtime_probe.UnitState,
    message: str,
) -> None:
    with pytest.raises(RuntimeError, match=message):
        validate_worker_sigkill_cleanup(
            worker_unit=unit,
            worker_gone=True,
            descendant_exit_results=_gone_descendants(),
            worker_cgroup_processes=0,
        )


def test_validate_worker_sigkill_cleanup_rejects_surviving_worker() -> None:
    with pytest.raises(RuntimeError, match="processus worker"):
        validate_worker_sigkill_cleanup(
            worker_unit=_failed_worker_unit(),
            worker_gone=False,
            descendant_exit_results=_gone_descendants(),
            worker_cgroup_processes=0,
        )


@pytest.mark.parametrize(
    "descendants",
    [
        _gone_descendants()[:3],
        [
            *_gone_descendants()[:3],
            {"role": "leaf", "pid": 204, "gone": False},
        ],
    ],
)
def test_validate_worker_sigkill_cleanup_rejects_surviving_or_missing_descendants(
    descendants: list[dict[str, object]],
) -> None:
    with pytest.raises(RuntimeError, match="descendants"):
        validate_worker_sigkill_cleanup(
            worker_unit=_failed_worker_unit(),
            worker_gone=True,
            descendant_exit_results=descendants,
            worker_cgroup_processes=0,
        )


def test_validate_worker_sigkill_cleanup_rejects_nonempty_cgroup() -> None:
    with pytest.raises(RuntimeError, match="cgroup worker"):
        validate_worker_sigkill_cleanup(
            worker_unit=_failed_worker_unit(),
            worker_gone=True,
            descendant_exit_results=_gone_descendants(),
            worker_cgroup_processes=1,
        )


def test_unit_state_preserves_unloaded_unit_without_runtime_properties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    completed = subprocess.CompletedProcess(
        args=["systemctl"],
        returncode=0,
        stdout="LoadState=not-found\n",
        stderr="",
    )
    monkeypatch.setattr(runtime_probe, "_run", lambda *_args, **_kwargs: completed)

    state = runtime_probe._unit_state("systemctl", "sensoriq-worker-test.service")

    assert state.load_state == "not-found"
    assert state.active_state == ""
    assert state.sub_state == ""
    assert state.control_group == ""
    assert state.result is None
    assert state.exec_main_code is None
    assert state.exec_main_status is None
    with pytest.raises(RuntimeError, match="métadonnées de sortie systemd indisponibles"):
        runtime_probe._require_unit_exit_state(
            state,
            scenario="SIGKILL du worker",
            expected_result="signal",
            expected_exec_main_code=2,
            expected_exec_main_status=9,
        )


def test_wait_unit_terminated_retries_unload_until_cgroup_is_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    checks = iter([False, False, True])
    monkeypatch.setattr(
        runtime_probe,
        "_unit_state",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("unit has been unloaded")),
    )
    monkeypatch.setattr(
        probe_utils,
        "unit_is_unloaded_and_cgroup_absent",
        lambda **_kwargs: next(checks),
    )
    monkeypatch.setattr(probe_utils.time, "sleep", lambda _delay: None)

    state = probe_utils.wait_unit_terminated(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        expected_control_group="/user.slice/sensoriq-worker-test.service",
        cgroup_root=Path("/sys/fs/cgroup"),
        timeout=2.0,
    )

    assert state.active_state == "inactive"
    assert state.sub_state == "dead"
    assert state.main_pid == 0
    assert state.result is None


def test_reset_failed_unit_accepts_unloaded_transient_unit_when_cgroup_is_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []
    completed = subprocess.CompletedProcess(
        args=["systemctl"],
        returncode=0,
        stdout="LoadState=not-found\nActiveState=inactive\n",
        stderr="",
    )

    def fake_run(arguments: list[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(arguments)
        return completed

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    monkeypatch.setattr(
        sigkill_probe,
        "unit_is_unloaded_and_cgroup_absent",
        lambda **_kwargs: True,
    )

    result = sigkill_probe._reset_failed_unit(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group="/user.slice/sensoriq-worker-test.service",
        cgroup_root=Path("/sys/fs/cgroup"),
    )

    assert result == "already_unloaded"
    assert len(calls) == 1
    assert "reset-failed" not in calls[0]


def test_reset_failed_unit_resets_loaded_failed_unit_with_minimal_properties(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[list[str]] = []

    def fake_run(arguments: list[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
        calls.append(arguments)
        if "reset-failed" in arguments:
            return subprocess.CompletedProcess(
                args=arguments,
                returncode=0,
                stdout="",
                stderr="",
            )
        return subprocess.CompletedProcess(
            args=arguments,
            returncode=0,
            stdout="LoadState=loaded\nActiveState=failed\n",
            stderr="",
        )

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    monkeypatch.setattr(
        runtime_probe,
        "_cgroup_directory",
        lambda *_args: Path("test-cgroup-fixture"),
    )
    monkeypatch.setattr(runtime_probe, "_count_cgroup_processes", lambda _path: 0)

    result = sigkill_probe._reset_failed_unit(
        systemctl="systemctl",
        unit_name="sensoriq-worker-test.service",
        control_group="/user.slice/sensoriq-worker-test.service",
        cgroup_root=Path("/sys/fs/cgroup"),
    )

    assert result == "reset"
    assert len(calls) == 2
    assert calls[1][1:] == ["--user", "reset-failed", "sensoriq-worker-test.service"]
