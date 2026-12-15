"""Contrat de cycle de vie et adaptateur subprocess du spike S2."""

# ruff: noqa: S603  (commandes de test locales, sans entrée externe)

from __future__ import annotations

import subprocess
import sys

from benchmarks.s2_executions.lifecycle import PopenWorkerLifecycle


def test_popen_lifecycle_reports_identity_and_exit_status() -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    lifecycle = PopenWorkerLifecycle(process)

    assert lifecycle.pid == process.pid
    assert lifecycle.wait(timeout=10) == 0
    assert lifecycle.returncode == 0
    assert not lifecycle.alive()
    lifecycle.close()


def test_popen_lifecycle_terminates_a_running_process() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    lifecycle = PopenWorkerLifecycle(process)

    assert lifecycle.alive()
    lifecycle.terminate()

    assert lifecycle.wait(timeout=10) != 0
    assert lifecycle.returncode is not None
    assert not lifecycle.alive()
    lifecycle.close()
