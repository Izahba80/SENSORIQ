# ruff: noqa: S101
from __future__ import annotations

from types import SimpleNamespace

import pytest
from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
from benchmarks.s2_executions import (
    systemd_supervisor_sigkill_descendant_tree_runtime_probe as sigkill_probe,
)
from benchmarks.s2_executions.systemd_supervisor_sigkill_descendant_tree_runtime_probe import (
    LINUX_SIGKILL_STATUS,
    validate_supervisor_sigkill_cleanup,
)


def _supervisor_exit() -> runtime_probe.UnitState:
    return runtime_probe.UnitState(
        active_state="failed",
        sub_state="failed",
        main_pid=0,
        control_group="",
        result="signal",
        exec_main_code=2,
        exec_main_status=LINUX_SIGKILL_STATUS,
    )


def _worker_unit() -> runtime_probe.UnitState:
    return runtime_probe.UnitState(
        active_state="inactive",
        sub_state="dead",
        main_pid=0,
        control_group="",
        result="success",
        exec_main_code=0,
        exec_main_status=0,
    )


def _descendants() -> list[dict[str, object]]:
    return [
        {"role": "branch", "pid": 201, "gone": True},
        {"role": "leaf", "pid": 202, "gone": True},
        {"role": "branch", "pid": 203, "gone": True},
        {"role": "leaf", "pid": 204, "gone": True},
    ]


def test_validate_supervisor_sigkill_cleanup_accepts_complete_removal() -> None:
    result = validate_supervisor_sigkill_cleanup(
        supervisor_exit=_supervisor_exit(),
        worker_unit=_worker_unit(),
        worker_gone=True,
        descendant_exit_results=_descendants(),
        worker_cgroup_processes=0,
        supervisor_cgroup_processes=0,
    )

    assert result == {
        "supervisor_gone": True,
        "worker_gone": True,
        "all_detached_descendants_gone": True,
        "worker_cgroup_empty": True,
        "supervisor_cgroup_empty": True,
    }


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("worker_gone", "worker est encore présent"),
        ("descendant", "descendants détachés"),
        ("worker_cgroup", "cgroup worker n'est pas vide"),
        ("supervisor_cgroup", "cgroup superviseur n'est pas vide"),
    ],
)
def test_validate_supervisor_sigkill_cleanup_rejects_residual_processes(
    field: str,
    message: str,
) -> None:
    values: dict[str, object] = {
        "supervisor_exit": _supervisor_exit(),
        "worker_unit": _worker_unit(),
        "worker_gone": True,
        "descendant_exit_results": _descendants(),
        "worker_cgroup_processes": 0,
        "supervisor_cgroup_processes": 0,
    }
    if field == "worker_gone":
        values["worker_gone"] = False
    elif field == "descendant":
        values["descendant_exit_results"] = [
            *_descendants()[:-1],
            {"role": "leaf", "pid": 204, "gone": False},
        ]
    elif field == "worker_cgroup":
        values["worker_cgroup_processes"] = 1
    elif field == "supervisor_cgroup":
        values["supervisor_cgroup_processes"] = 1

    with pytest.raises(RuntimeError, match=message):
        validate_supervisor_sigkill_cleanup(**values)  # type: ignore[arg-type]


def test_validate_supervisor_sigkill_cleanup_requires_sigkill_exit_metadata() -> None:
    normal_exit = runtime_probe.UnitState(
        active_state="inactive",
        sub_state="dead",
        main_pid=0,
        control_group="",
        result="success",
        exec_main_code=1,
        exec_main_status=0,
    )

    with pytest.raises(RuntimeError, match="code de sortie inattendu"):
        validate_supervisor_sigkill_cleanup(
            supervisor_exit=normal_exit,
            worker_unit=_worker_unit(),
            worker_gone=True,
            descendant_exit_results=_descendants(),
            worker_cgroup_processes=0,
            supervisor_cgroup_processes=0,
        )


def test_read_worker_dependency_properties_requests_parser_and_dependency_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> SimpleNamespace:
        captured.append(command)
        return SimpleNamespace(
            returncode=0,
            stdout="\n".join(
                [
                    "ActiveState=active",
                    "SubState=running",
                    "MainPID=1234",
                    "ControlGroup=/user.slice/test-worker.scope",
                    "KillMode=control-group",
                    "BindsTo=sensoriq-supervisor-test.service",
                    "After=sensoriq-supervisor-test.service",
                ]
            ),
            stderr="",
        )

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    properties = sigkill_probe._read_worker_dependency_properties(
        systemctl="/usr/bin/systemctl",
        unit_name="sensoriq-worker-test.service",
    )

    assert properties["ActiveState"] == "active"
    assert properties["SubState"] == "running"
    assert properties["MainPID"] == "1234"
    assert properties["ControlGroup"] == "/user.slice/test-worker.scope"
    assert properties["KillMode"] == "control-group"
    assert properties["BindsTo"] == "sensoriq-supervisor-test.service"
    assert properties["After"] == "sensoriq-supervisor-test.service"
    assert captured == [
        [
            "/usr/bin/systemctl",
            "--user",
            "show",
            "sensoriq-worker-test.service",
            "--no-pager",
            "--property=ActiveState",
            "--property=SubState",
            "--property=MainPID",
            "--property=ControlGroup",
            "--property=KillMode",
            "--property=BindsTo",
            "--property=After",
        ]
    ]



def test_reset_failed_units_skips_inactive_transient_unit_and_resets_failed_supervisor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> SimpleNamespace:
        captured.append(command)
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)
    result = sigkill_probe._reset_failed_units(
        systemctl="/usr/bin/systemctl",
        unit_states={
            "sensoriq-worker-test.service": _worker_unit(),
            "sensoriq-supervisor-test.service": _supervisor_exit(),
        },
    )

    assert result == {
        "sensoriq-worker-test.service": "not_required_inactive",
        "sensoriq-supervisor-test.service": "reset",
    }
    assert captured == [
        [
            "/usr/bin/systemctl",
            "--user",
            "reset-failed",
            "sensoriq-supervisor-test.service",
        ]
    ]


def test_reset_failed_units_propagates_real_systemctl_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(command: list[str], **_: object) -> SimpleNamespace:
        return SimpleNamespace(returncode=1, stderr="manager unavailable")

    monkeypatch.setattr(runtime_probe, "_run", fake_run)

    with pytest.raises(RuntimeError, match="manager unavailable"):
        sigkill_probe._reset_failed_units(
            systemctl="/usr/bin/systemctl",
            unit_states={"sensoriq-supervisor-test.service": _supervisor_exit()},
        )
