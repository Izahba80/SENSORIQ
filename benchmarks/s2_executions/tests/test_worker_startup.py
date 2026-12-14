"""Politique d'installation de la protection contre la disparition du parent."""

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest
from benchmarks.s2_executions import worker


def test_linux_parent_death_guard_failure_stops_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: False)

    with pytest.raises(RuntimeError, match="PR_SET_PDEATHSIG"):
        worker._require_parent_death_protection(True)


def test_linux_parent_death_guard_success_allows_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: True)

    worker._require_parent_death_protection(True)


def test_parent_death_guard_is_not_required_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(worker.sys, "platform", "linux")

    def unexpected_call() -> bool:
        raise AssertionError("la protection ne devait pas être appelée")

    monkeypatch.setattr(worker.platform_ops, "die_with_parent", unexpected_call)
    worker._require_parent_death_protection(False)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_non_linux_platforms_do_not_require_linux_parent_death_guard(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    monkeypatch.setattr(worker.sys, "platform", platform)

    def unexpected_call() -> bool:
        raise AssertionError("PR_SET_PDEATHSIG ne doit pas être appelé hors Linux")

    monkeypatch.setattr(worker.platform_ops, "die_with_parent", unexpected_call)
    worker._require_parent_death_protection(True)


def test_main_installs_parent_guard_before_spawning_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    monkeypatch.setattr(worker.sys, "platform", "linux")
    monkeypatch.setattr(
        worker,
        "_parse",
        lambda argv: SimpleNamespace(die_with_parent=True, spawn_child_first="child.pid"),
    )
    monkeypatch.setattr(worker.platform_ops, "die_with_parent", lambda: False)
    spawned: list[str] = []
    monkeypatch.setattr(worker, "_spawn_child_first", spawned.append)

    with pytest.raises(RuntimeError, match="PR_SET_PDEATHSIG"):
        worker.main([])

    if spawned:
        raise AssertionError(f"Un enfant a été lancé malgré l'echec de la protection : {spawned}")


@pytest.mark.skipif(sys.platform != "linux", reason="test du signal de parent propre à Linux")
def test_linux_parent_death_signal_kills_worker_and_descendant(tmp_path: Path) -> None:
    """La mort du parent arrête le worker et les fils restés dans son groupe POSIX."""
    ready_file = tmp_path / "worker-ready"

    child_code = (
        "import os, subprocess, sys, time\n"
        "from pathlib import Path\n"
        "from benchmarks.s2_executions._posix import die_with_parent\n"
        "if not die_with_parent(): raise SystemExit(2)\n"
        "grandchild = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"Path({str(ready_file)!r}).write_text("
        "f'{os.getpid()} {grandchild.pid}', encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    parent_code = (
        "import subprocess, sys, time, os\n"
        "from pathlib import Path\n"
        f"ready = Path({str(ready_file)!r})\n"
        f"child = subprocess.Popen([sys.executable, '-c', "
        f"{child_code!r}], start_new_session=True)\n"
        "deadline = time.monotonic() + 10\n"
        "while not ready.exists():\n"
        "    if child.poll() is not None: raise SystemExit('worker exited before readiness')\n"
        "    if time.monotonic() >= deadline: raise SystemExit('worker readiness timeout')\n"
        "    time.sleep(0.02)\n"
        "os._exit(0)\n"
    )

    parent = subprocess.Popen(  # noqa: S603 - exécutable Python et code de test contrôlés localement
        [sys.executable, "-c", parent_code],
        cwd=Path.cwd(),
        start_new_session=True,
    )
    try:
        parent.wait(timeout=15)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(parent.pid, signal.SIGKILL)
        parent.wait(timeout=5)
        raise
    if parent.returncode:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(parent.pid, signal.SIGKILL)
        raise subprocess.CalledProcessError(parent.returncode, parent.args)

    worker_pid, descendant_pid = map(int, ready_file.read_text(encoding="utf-8").split())
    try:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if all(_process_gone(pid) for pid in (worker_pid, descendant_pid)):
                return
            time.sleep(0.05)
        pytest.fail(
            "après la disparition du parent, des processus sont encore vivants : "
            f"worker={worker_pid}, descendant={descendant_pid}"
        )
    finally:
        for pid in (worker_pid, descendant_pid):
            with contextlib.suppress(psutil.Error):
                proc = psutil.Process(pid)
                if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                    proc.kill()
                    proc.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "linux", reason="test du signal de parent propre à Linux")
def test_linux_parent_death_does_not_kill_detached_descendant(tmp_path: Path) -> None:
    """Documente la limite : un descendant dans une nouvelle session échappe au groupe."""
    ready_file = tmp_path / "detached-worker-ready"
    child_code = (
        "import os, subprocess, sys, time\n"
        "from pathlib import Path\n"
        "from benchmarks.s2_executions._posix import die_with_parent\n"
        "if not die_with_parent(): raise SystemExit(2)\n"
        "detached = subprocess.Popen("
        "[sys.executable, '-c', 'import time; time.sleep(60)'], "
        "start_new_session=True)\n"
        f"Path({str(ready_file)!r}).write_text("
        "f'{os.getpid()} {detached.pid}', encoding='utf-8')\n"
        "time.sleep(60)\n"
    )
    parent_code = (
        "import subprocess, sys, time, os\n"
        "from pathlib import Path\n"
        f"ready = Path({str(ready_file)!r})\n"
        f"worker = subprocess.Popen([sys.executable, '-c', "
        f"{child_code!r}], start_new_session=True)\n"
        "deadline = time.monotonic() + 10\n"
        "while not ready.exists():\n"
        "    if worker.poll() is not None: raise SystemExit('worker exited early')\n"
        "    if time.monotonic() >= deadline: raise SystemExit('worker readiness timeout')\n"
        "    time.sleep(0.02)\n"
        "os._exit(0)\n"
    )

    parent = subprocess.Popen(  # noqa: S603 - exécutable Python et code de test contrôlés localement
        [sys.executable, "-c", parent_code],
        cwd=Path.cwd(),
        start_new_session=True,
    )
    try:
        parent.wait(timeout=15)
        if parent.returncode:
            raise subprocess.CalledProcessError(parent.returncode, parent.args)
        worker_pid, detached_pid = map(int, ready_file.read_text(encoding="utf-8").split())
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not _process_gone(worker_pid):
            time.sleep(0.05)
        if not _process_gone(worker_pid):
            pytest.fail("le worker aurait dû être arrêté")
        try:
            detached = psutil.Process(detached_pid)
            if not detached.is_running():
                pytest.fail("le descendant détaché aurait dû survivre")
            if detached.status() == psutil.STATUS_ZOMBIE:
                pytest.fail("le descendant détaché ne doit pas être zombie")
        except psutil.NoSuchProcess:
            pytest.fail("le descendant détaché a disparu : la limite n'est plus reproduite")
    finally:
        if parent.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(parent.pid, signal.SIGKILL)
            parent.wait(timeout=5)
        if ready_file.exists():
            for pid in map(int, ready_file.read_text(encoding="utf-8").split()):
                with contextlib.suppress(psutil.Error):
                    proc = psutil.Process(pid)
                    if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                        proc.kill()
                        proc.wait(timeout=5)


def _process_gone(pid: int) -> bool:
    """Un PID encore présent, y compris zombie, ne compte pas comme disparu."""
    try:
        psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    return False


@pytest.mark.skipif(sys.platform != "linux", reason="PR_SET_PDEATHSIG est propre à Linux")
@pytest.mark.parametrize(
    ("parent_pids", "expected"),
    [([1234, 5678], False), ([1234, 1234], True)],
)
def test_parent_death_guard_detects_parent_replacement_race(
    monkeypatch: pytest.MonkeyPatch,
    parent_pids: list[int],
    expected: bool,
) -> None:
    from benchmarks.s2_executions import _posix

    class FakeLibC:
        def prctl(self, *_args: int) -> int:
            return 0

    observed = iter(parent_pids)
    monkeypatch.setattr(_posix.os, "getppid", lambda: next(observed))
    monkeypatch.setattr(_posix.ctypes, "CDLL", lambda *_args, **_kwargs: FakeLibC())
    monkeypatch.setattr(_posix.signal, "signal", lambda *_args: signal.SIG_DFL)

    assert _posix.die_with_parent() is expected  # noqa: S101
