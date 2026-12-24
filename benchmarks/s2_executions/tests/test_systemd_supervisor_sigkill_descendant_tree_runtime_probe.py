# ruff: noqa: S101
from __future__ import annotations

import pytest
from benchmarks.s2_executions import systemd_supervisor_runtime_probe as runtime_probe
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
