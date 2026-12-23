# ruff: noqa: S101

from benchmarks.s2_executions.systemd_memory_max_runtime_probe import (
    memory_limit_termination_confirmed,
)


def test_accepts_cgroup_oom_and_systemd_oom_kill() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 1, "oom_kill": 0}
    terminal = {
        "ActiveState": "failed",
        "Result": "oom-kill",
        "ExecMainStatus": "9",
    }

    assert memory_limit_termination_confirmed(baseline, final, terminal)


def test_accepts_systemd_oom_when_cgroup_is_removed_after_allocation_starts() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 0, "oom_kill": 0}
    terminal = {
        "ActiveState": "failed",
        "Result": "oom-kill",
        "ExecMainStatus": "9",
        "MemoryMax": str(64 * 1024 * 1024),
        "MemorySwapMax": "0",
        "allocation_started": "true",
        "allocation_completed": "false",
    }

    assert memory_limit_termination_confirmed(baseline, final, terminal)


def test_rejects_oom_event_without_systemd_confirmation() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 1, "oom_kill": 0}
    terminal = {"ActiveState": "active", "Result": "success"}

    assert not memory_limit_termination_confirmed(baseline, final, terminal)


def test_rejects_systemd_oom_without_cgroup_evidence() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 0, "oom_kill": 0}
    terminal = {"ActiveState": "failed", "Result": "oom-kill"}

    assert not memory_limit_termination_confirmed(baseline, final, terminal)

def test_runtime_probe_supplies_complete_start_worker_contract() -> None:
    """Keep the live probe aligned with the controller's mandatory API."""
    import ast
    from pathlib import Path

    source_path = (
        Path(__file__).parents[1] / "systemd_memory_max_runtime_probe.py"
    )
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "start_worker"
    ]

    assert len(calls) == 1
    supplied = {keyword.arg for keyword in calls[0].keywords}
    assert {
        "unit_name",
        "supervisor_unit",
        "supervisor_identity",
        "command",
        "working_directory",
        "log_path",
        "memory_max_bytes",
        "readiness_server",
        "generation_id",
        "worker_uuid",
        "expected_instance_id",
        "expected_token",
    } <= supplied
