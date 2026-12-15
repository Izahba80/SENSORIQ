from benchmarks.s2_executions.systemd_memory_max_runtime_probe import (
    memory_limit_termination_confirmed,
)


def test_memory_limit_termination_accepts_cgroup_oom_and_systemd_oom_kill() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 1, "oom_kill": 0}
    terminal = {"ActiveState": "failed", "Result": "oom-kill", "ExecMainStatus": "9"}

    assert memory_limit_termination_confirmed(baseline, final, terminal)


def test_memory_limit_termination_rejects_oom_event_without_systemd_confirmation() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 1, "oom_kill": 0}
    terminal = {"ActiveState": "active", "Result": "success"}

    assert not memory_limit_termination_confirmed(baseline, final, terminal)


def test_memory_limit_termination_rejects_systemd_oom_without_cgroup_evidence() -> None:
    baseline = {"oom": 0, "oom_kill": 0}
    final = {"oom": 0, "oom_kill": 0}
    terminal = {"ActiveState": "failed", "Result": "oom-kill"}

    assert not memory_limit_termination_confirmed(baseline, final, terminal)
