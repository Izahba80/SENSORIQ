from unittest import TestCase

from benchmarks.s2_executions.systemd_memory_max_runtime_probe import (
    memory_limit_termination_confirmed,
)


class TestMemoryLimitTermination(TestCase):
    def test_accepts_cgroup_oom_and_systemd_oom_kill(self) -> None:
        baseline = {"oom": 0, "oom_kill": 0}
        final = {"oom": 1, "oom_kill": 0}
        terminal = {
            "ActiveState": "failed",
            "Result": "oom-kill",
            "ExecMainStatus": "9",
        }

        self.assertTrue(
            memory_limit_termination_confirmed(baseline, final, terminal)
        )

    def test_rejects_oom_event_without_systemd_confirmation(self) -> None:
        baseline = {"oom": 0, "oom_kill": 0}
        final = {"oom": 1, "oom_kill": 0}
        terminal = {"ActiveState": "active", "Result": "success"}

        self.assertFalse(
            memory_limit_termination_confirmed(baseline, final, terminal)
        )

    def test_rejects_systemd_oom_without_cgroup_evidence(self) -> None:
        baseline = {"oom": 0, "oom_kill": 0}
        final = {"oom": 0, "oom_kill": 0}
        terminal = {"ActiveState": "failed", "Result": "oom-kill"}

        self.assertFalse(
            memory_limit_termination_confirmed(baseline, final, terminal)
        )
