"""Contrat de cycle de vie et adaptateur subprocess du spike S2."""

# ruff: noqa: S101  (assert est l'idiome des tests pytest)

from __future__ import annotations

import subprocess
import sys

import pytest
from benchmarks.s2_executions.lifecycle import (
    ContainmentNotEmptyError,
    ContainmentStateError,
    PopenWorkerLifecycle,
)


class FakeContainment:
    def __init__(self) -> None:
        self.killed = 0
        self.closed = 0
        self.active_value = 1

    def contains(self, pid: int) -> bool:
        return pid == 4242

    def active_processes(self) -> int:
        if self.closed:
            return -1
        return 0 if self.killed else self.active_value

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
    containment.killed = 1  # le test a constaté la disparition du seul membre connu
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
        assert lifecycle.memory_usage_mb() == 12.5
    finally:
        lifecycle.terminate()
        lifecycle.wait(timeout=10)
        lifecycle.close()


def test_wait_for_empty_returns_false_until_backend_reports_zero() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    containment = FakeContainment()
    lifecycle = PopenWorkerLifecycle(process, containment)

    assert lifecycle.wait_for_empty(timeout=0.01) is False
    lifecycle.terminate()
    lifecycle.wait(timeout=10)
    assert lifecycle.wait_for_empty(timeout=0.1) is True
    lifecycle.close()


def test_unknown_containment_state_fails_closed() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    containment = FakeContainment()
    containment.active_value = -1
    lifecycle = PopenWorkerLifecycle(process, containment)

    try:
        with pytest.raises(ContainmentStateError, match="inconnu"):
            lifecycle.wait_for_empty(timeout=0.1)
        with pytest.raises(ContainmentStateError, match="inconnu"):
            lifecycle.close()
    finally:
        containment.active_value = 1
        lifecycle.terminate()
        lifecycle.wait(timeout=10)
        lifecycle.close()


def test_close_rejects_nonempty_containment() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    containment = FakeContainment()
    lifecycle = PopenWorkerLifecycle(process, containment)

    try:
        with pytest.raises(ContainmentNotEmptyError, match="encore actifs"):
            lifecycle.close()
    finally:
        lifecycle.terminate()
        lifecycle.wait(timeout=10)
        lifecycle.close()


def test_popen_lifecycle_close_is_idempotent_after_containment_close() -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait(timeout=10)
    containment = FakeContainment()
    containment.killed = 1
    lifecycle = PopenWorkerLifecycle(process, containment)

    lifecycle.close()
    lifecycle.close()

    assert containment.closed == 1
