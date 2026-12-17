"""Contrat de cycle de vie et adaptateur subprocess du spike S2."""

# ruff: noqa: S101  (assert est l'idiome des tests pytest)

from __future__ import annotations

import subprocess
import sys

from benchmarks.s2_executions.lifecycle import PopenWorkerLifecycle


class FakeContainment:
    def __init__(self) -> None:
        self.killed = 0
        self.closed = 0

    def contains(self, pid: int) -> bool:
        return pid == 4242

    def active_processes(self) -> int:
        return 0 if self.killed else 1

    def kill_tree(self) -> None:
        self.killed += 1

    def close(self) -> None:
        self.closed += 1


def test_popen_lifecycle_reports_identity_and_exit_status() -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    containment = FakeContainment()
    lifecycle = PopenWorkerLifecycle(process, containment)

    assert lifecycle.pid == process.pid
    assert lifecycle.wait(timeout=10) == 0
    assert lifecycle.returncode == 0
    assert not lifecycle.alive()
    lifecycle.close()
    assert containment.closed == 1


def test_popen_lifecycle_terminates_the_contained_process_tree() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    containment = FakeContainment()
    lifecycle = PopenWorkerLifecycle(process, containment)

    assert lifecycle.alive()
    lifecycle.terminate()

    assert containment.killed == 1
    assert lifecycle.wait(timeout=10) != 0
    assert lifecycle.returncode is not None
    assert not lifecycle.alive()
    lifecycle.close()
    assert containment.closed == 1


def test_popen_lifecycle_uses_injected_memory_reader() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    containment = FakeContainment()
    lifecycle = PopenWorkerLifecycle(process, containment, memory_reader=lambda pid: 12.5)

    try:
        assert lifecycle.rss_memory_usage_mb() == 12.5
    finally:
        lifecycle.terminate()
        lifecycle.wait(timeout=10)
        lifecycle.close()
