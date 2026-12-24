# ruff: noqa: S101
from __future__ import annotations

from dataclasses import replace

import pytest
from benchmarks.s2_executions.supervisor_identity import (
    supervisor_unit_name,
    worker_unit_name,
)
from benchmarks.s2_executions.systemd_supervisor_multi_generation_runtime_probe import (
    validate_generation_isolation,
)
from benchmarks.s2_executions.systemd_supervisor_runtime_probe import (
    GenerationProbe,
    WorkerProbe,
)


def _generation(index: int) -> GenerationProbe:
    generation_id = f"{index:032x}"
    worker_uuid = f"{index + 10:032x}"
    worker = WorkerProbe(
        worker_uuid=worker_uuid,
        unit_name=worker_unit_name(generation_id, worker_uuid),
        pid=2000 + index,
        start_time_ticks=3000 + index,
        control_group=f"/user.slice/{worker_unit_name(generation_id, worker_uuid)}",
        memory_max_bytes=536870912,
        memory_current_bytes=1024,
        memory_source="cgroup_memory_current",
        log_path=f"/tmp/{worker_uuid}.log",
    )
    return GenerationProbe(
        generation_id=generation_id,
        unit_name=supervisor_unit_name(generation_id),
        supervisor_pid=1000 + index,
        supervisor_start_time_ticks=4000 + index,
        control_group=f"/user.slice/{supervisor_unit_name(generation_id)}",
        initial_status={},
        worker=worker,
    )


def test_validate_generation_isolation_accepts_two_disjoint_generations() -> None:
    report = validate_generation_isolation([_generation(1), _generation(2)])

    assert report == {
        "generation_ids_distinct": True,
        "supervisor_units_distinct": True,
        "supervisor_pids_distinct": True,
        "supervisor_cgroups_distinct": True,
        "worker_uuids_distinct": True,
        "worker_pids_distinct": True,
        "worker_units_distinct": True,
        "worker_cgroups_distinct": True,
        "all_daemon_worker_units_distinct": True,
        "all_daemon_worker_pids_distinct": True,
        "all_daemon_worker_cgroups_distinct": True,
    }


def test_validate_generation_isolation_requires_exactly_two_generations() -> None:
    with pytest.raises(RuntimeError, match="exactement deux"):
        validate_generation_isolation([_generation(1)])


def test_validate_generation_isolation_rejects_duplicate_generation_id() -> None:
    first = _generation(1)
    second = replace(_generation(2), generation_id=first.generation_id)

    with pytest.raises(RuntimeError, match="collision d'identifiant"):
        validate_generation_isolation([first, second])


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("supervisor_pid", "collision ou PID Supervisor"),
        ("supervisor_cgroup", "collision de cgroup Supervisor"),
        ("worker_uuid", "collision d'UUID worker"),
        ("worker_pid", "collision ou PID worker"),
        ("worker_cgroup", "collision de cgroup worker"),
        ("daemon_worker_pid", "collision de PID entre daemon et workers"),
        ("daemon_worker_cgroup", "collision de cgroup entre daemon et workers"),
    ],
)
def test_validate_generation_isolation_rejects_identity_collisions(
    field: str,
    message: str,
) -> None:
    first = _generation(1)
    second = _generation(2)
    if field == "supervisor_pid":
        second = replace(second, supervisor_pid=first.supervisor_pid)
    elif field == "supervisor_cgroup":
        second = replace(second, control_group=first.control_group)
    elif field == "worker_uuid":
        second_worker = replace(
            second.worker,
            worker_uuid=first.worker.worker_uuid,
            unit_name=worker_unit_name(second.generation_id, first.worker.worker_uuid),
        )
        second = replace(second, worker=second_worker)
    elif field == "worker_pid":
        second = replace(second, worker=replace(second.worker, pid=first.worker.pid))
    elif field == "worker_cgroup":
        second = replace(
            second,
            worker=replace(second.worker, control_group=first.worker.control_group),
        )
    elif field == "daemon_worker_pid":
        second = replace(second, worker=replace(second.worker, pid=first.supervisor_pid))
    elif field == "daemon_worker_cgroup":
        second = replace(
            second,
            worker=replace(second.worker, control_group=first.control_group),
        )

    with pytest.raises(RuntimeError, match=message):
        validate_generation_isolation([first, second])


def test_validate_generation_isolation_rejects_worker_unit_from_other_generation() -> None:
    first = _generation(1)
    second = _generation(2)
    second = replace(
        second,
        worker=replace(second.worker, unit_name=first.worker.unit_name),
    )

    with pytest.raises(RuntimeError, match="unité worker ne correspond pas"):
        validate_generation_isolation([first, second])


def test_validate_generation_isolation_rejects_supervisor_worker_unit_collision() -> None:
    first = _generation(1)
    second = _generation(2)
    second = replace(
        second,
        worker=replace(second.worker, unit_name=first.unit_name),
    )

    with pytest.raises(RuntimeError, match="unité worker ne correspond pas"):
        validate_generation_isolation([first, second])
