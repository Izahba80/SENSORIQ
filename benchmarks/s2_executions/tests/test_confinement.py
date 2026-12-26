# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Confinement des workers : protocole de démarrage et arrêt de tout l'arbre de processus."""

import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

import psutil
import pytest
from benchmarks.s2_executions import confine, platform_ops, store
from benchmarks.s2_executions.supervisor import Supervisor


# --- protocole de démarrage (indépendant de la plateforme, avec de faux objets) --------------
class FakePopen:
    pid = 4242

    def __init__(self, log: list[str]) -> None:
        self._log = log

    def kill(self) -> None:
        self._log.append("popen.kill")

    def wait(self, timeout: float | None = None) -> int:
        self._log.append("popen.wait")
        return 0


class FakeContainer:
    def __init__(
        self,
        log: list[str],
        *,
        attach_error: BaseException | None = None,
        member: bool = True,
        kill_error: BaseException | None = None,
    ) -> None:
        self._log = log
        self._attach_error = attach_error
        self._member = member
        self._kill_error = kill_error

    def attach(self, pid: int) -> None:
        self._log.append("attach")
        if self._attach_error:
            raise self._attach_error

    def contains(self, pid: int) -> bool:
        self._log.append("contains")
        return self._member

    def kill_tree(self) -> None:
        self._log.append("kill_tree")
        if self._kill_error:
            raise self._kill_error

    def close(self) -> None:
        self._log.append("close")


def _launch(log: list[str], container: FakeContainer) -> subprocess.Popen[bytes]:
    popen = FakePopen(log)

    def spawn() -> subprocess.Popen[bytes]:
        log.append("spawn")
        return popen  # type: ignore[return-value]

    def resume(_: Any) -> None:
        log.append("resume")

    return confine.launch_confined(spawn, container, resume)


def test_process_is_resumed_only_after_attach_and_confirmed_membership() -> None:
    log: list[str] = []
    _launch(log, FakeContainer(log))
    assert log == ["spawn", "attach", "contains", "resume"]  # jamais de reprise avant confirmation


def test_attach_failure_kills_the_process_before_it_ever_runs() -> None:
    log: list[str] = []
    with pytest.raises(OSError, match="refusé"):
        _launch(log, FakeContainer(log, attach_error=OSError("refusé")))
    assert "resume" not in log
    assert log == ["spawn", "attach", "kill_tree", "popen.kill", "popen.wait", "close"]


def test_unconfirmed_membership_is_treated_as_a_failure() -> None:
    log: list[str] = []
    with pytest.raises(confine.ConfinementError):
        _launch(log, FakeContainer(log, member=False))
    assert "resume" not in log
    assert "popen.kill" in log
    assert "close" in log


def test_interruption_during_attach_still_cleans_up() -> None:
    log: list[str] = []
    with pytest.raises(KeyboardInterrupt):
        _launch(log, FakeContainer(log, attach_error=KeyboardInterrupt()))
    assert "resume" not in log
    assert "popen.kill" in log


def test_cleanup_errors_never_mask_the_original_error() -> None:
    log: list[str] = []
    container = FakeContainer(log, attach_error=OSError("cause"), kill_error=RuntimeError("bruit"))
    with pytest.raises(OSError, match="cause"):
        _launch(log, container)
    assert "popen.kill" in log  # le nettoyage continue malgré l'échec de kill_tree


def test_spawn_failure_closes_container_without_masking_original_error() -> None:
    log: list[str] = []

    class CloseErrorContainer(FakeContainer):
        def close(self) -> None:
            self._log.append("close")
            raise RuntimeError("échec de fermeture")

    container = CloseErrorContainer(log)

    def spawn() -> subprocess.Popen[bytes]:
        log.append("spawn")
        raise OSError("création du processus refusée")

    with pytest.raises(OSError, match="création du processus refusée"):
        confine.launch_confined(spawn, container, lambda _: None)

    assert log == ["spawn", "close"]


# --- arbre de processus réel (Linux, macOS et Windows) ---------------------------------------
def _gone(pid: int | None) -> bool:
    """Un PID encore présent, y compris zombie, ne compte pas comme disparu."""
    if pid is None:
        return True
    try:
        psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    return False


def _wait(predicate: Callable[[], bool], timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _read_pids(path: Path) -> dict[str, int | None]:
    import json

    data: dict[str, int | None] = json.loads(path.read_text(encoding="utf-8"))
    return data


def test_killing_the_worker_kills_its_grandchild(tmp_path: Path) -> None:
    db = tmp_path / "queue.db"
    store.init_db(db)
    pid_file = tmp_path / "pids.json"
    with closing(store.connect(db)) as conn:
        store.enqueue(
            conn, "ignore_cancel", {"seconds": 120, "spawn_child": True, "pid_file": str(pid_file)}
        )
    sup = Supervisor(db, tmp_path / "w")
    try:
        handle = sup.spawn("w", idle_exit=0)
        assert _wait(pid_file.exists), "le worker n'a pas démarré (voir son journal)"
        pids = _read_pids(pid_file)
        assert not _gone(pids["child"])
        sup.kill(handle, "test")
        assert _wait(lambda: _gone(pids["worker"]) and _gone(pids["child"]))
        assert _wait(lambda: handle.lifecycle.active_processes() == 0)
    finally:
        sup.close()


def test_grandchild_created_on_the_first_instruction_is_confined_too(tmp_path: Path) -> None:
    """Un fils créé dès la toute 1re action du worker ne doit jamais échapper au conteneur."""
    db = tmp_path / "queue.db"
    store.init_db(db)
    pid_file = tmp_path / "first.json"
    sup = Supervisor(db, tmp_path / "w")
    try:
        handle = sup.spawn("w", idle_exit=0, spawn_child_first=pid_file)
        assert _wait(pid_file.exists), "le worker n'a pas démarré (voir son journal)"
        pids = _read_pids(pid_file)
        assert handle.lifecycle.contains(handle.lifecycle.pid)
        sup.kill(handle, "test")
        assert _wait(lambda: _gone(pids["worker"]) and _gone(pids["child"]))
        assert _wait(lambda: handle.lifecycle.active_processes() == 0)
    finally:
        sup.close()


# --- spécifique à Windows : à exécuter sur ta machine (ignoré ailleurs) -----------------------
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="création suspendue : Windows")


@windows_only
def test_windows_process_does_not_run_before_resume(tmp_path: Path) -> None:
    marker = tmp_path / "started.txt"
    code = f"import pathlib, time; pathlib.Path(r'{marker}').write_text('x'); time.sleep(30)"
    container = platform_ops.Containment()
    seen_before_resume: list[bool] = []

    def resume(popen: subprocess.Popen[bytes]) -> None:
        time.sleep(1.0)  # largement de quoi démarrer si le processus n'était pas suspendu
        seen_before_resume.append(marker.exists())
        platform_ops.resume(popen)

    popen = confine.launch_confined(
        lambda: platform_ops.spawn(
            [sys.executable, "-c", code], cwd=tmp_path, stdout=subprocess.DEVNULL
        ),
        container,
        resume,
    )
    try:
        assert _wait(marker.exists), "le processus ne s'est jamais exécuté après la reprise"
        assert seen_before_resume == [False]  # il n'a rien exécuté avant la reprise
        # Sous Windows avec le lanceur Python d'un venv, sys.executable peut
        # créer un interpréteur enfant. Les deux processus doivent appartenir au Job.
        process_tree = [
            psutil.Process(popen.pid),
            *psutil.Process(popen.pid).children(recursive=True),
        ]
        assert all(container.contains(process.pid) for process in process_tree)
        assert container.active_processes() == len(process_tree), (
            "le compteur du Job Object doit correspondre à l'arbre réel du worker"
        )
    finally:
        container.kill_tree()
        popen.wait(timeout=10)
        assert container.active_processes() == 0
        container.close()


@windows_only
def test_windows_job_does_not_contain_unrelated_processes(tmp_path: Path) -> None:
    container = platform_ops.Containment()
    try:
        assert container.contains(psutil.Process().pid) is False
    finally:
        container.close()


@windows_only
def test_windows_closed_or_unqueryable_job_reports_unknown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import _win

    container = _win.Containment.__new__(_win.Containment)
    container._job = None
    assert container.active_processes() == -1

    container._job = 1
    monkeypatch.setattr(_win._kernel32, "QueryInformationJobObject", lambda *_args: False)
    assert container.active_processes() == -1


@windows_only
def test_windows_job_termination_failure_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from benchmarks.s2_executions import _win

    container = _win.Containment.__new__(_win.Containment)
    container._job = 1
    monkeypatch.setattr(_win._kernel32, "TerminateJobObject", lambda *_args: False)
    monkeypatch.setattr(_win.ctypes, "get_last_error", lambda: 5)

    with pytest.raises(OSError, match=r"\[WinError 5\]"):
        container.kill_tree()
