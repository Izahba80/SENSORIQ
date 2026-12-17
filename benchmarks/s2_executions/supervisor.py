"""Superviseur du spike S2 : lance les workers, les confine, surveille mémoire et décès."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psutil
from benchmarks.s2_executions import confine, lifecycle, platform_ops, store
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class WorkerHandle:
    """Un worker lancé et son cycle de vie backend."""

    worker_id: str
    worker_label: str
    lifecycle: lifecycle.WorkerLifecycle
    spawned_at: float
    stats_path: Path
    log_path: Path
    peak_rss_mb: float = 0.0
    killed: bool = False
    handled_death: bool = False
    events: list[dict[str, Any]] = field(default_factory=list)

    def alive(self) -> bool:
        return self.lifecycle.alive()


def tree_rss_mb(pid: int) -> float:
    """Mémoire résidente CUMULÉE du processus et de ses descendants, en Mio (0 s'il a disparu)."""
    try:
        proc = psutil.Process(pid)
        total = proc.memory_info().rss
        for child in proc.children(recursive=True):
            try:
                total += child.memory_info().rss
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0
    return total / (1024 * 1024)


class Supervisor:
    """Lance des workers et applique les politiques testées par le spike."""

    def __init__(
        self,
        db: Path,
        workdir: Path,
        *,
        sample_ms: int = 100,
        mem_limit_mb: int | None = None,
        watch_deaths: bool = False,
        synchronous: str = "NORMAL",
        resource_governor: SQLiteResourceGovernor | None = None,
    ) -> None:
        self.db = db
        self.workdir = workdir
        self.objects_dir = workdir / "objects"
        self.scratch_dir = workdir / "scratch"
        for directory in (workdir, self.objects_dir, self.scratch_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.sample_ms = sample_ms
        # Garde-fou RSS : somme échantillonnée de l'arbre, arrêt APRÈS détection (voir limits.py).
        self.mem_limit_mb = mem_limit_mb
        self.watch_deaths = watch_deaths
        self.synchronous = synchronous
        self.resource_governor = resource_governor
        self.handles: list[WorkerHandle] = []
        self._stop = threading.Event()
        self._monitor: threading.Thread | None = None

    def spawn(
        self,
        worker_id: str,
        *,
        max_jobs: int = 0,
        idle_exit: float = 2.0,
        heartbeat_s: float = 0.5,
        cancel_poll_ms: int = 100,
        poll_ms: int = 20,
        preimport: str = "",
        os_limit_mb: int = 0,
        os_mechanism: str = "none",
        die_with_parent: bool = True,
        spawn_child_first: Path | None = None,
    ) -> WorkerHandle:
        """Lance un worker CONFINÉ avec une identité d'instance globalement unique.

        ``worker_id`` est un libellé lisible, pas une identité de propriété ni un nom de fichier.
        L'identifiant interne UUID évite les collisions entre superviseurs, même si deux appels
        réutilisent le même libellé ou le même répertoire de travail.
        """
        if (
            die_with_parent
            and sys.platform.startswith("linux")
            and threading.current_thread() is not threading.main_thread()
        ):
            raise RuntimeError(
                "les workers protégés par PR_SET_PDEATHSIG doivent être lancés "
                "depuis le thread principal"
            )
        worker_label = worker_id.strip()
        if not worker_label:
            raise ValueError("worker_id doit être un libellé non vide")
        instance_id = uuid.uuid4().hex
        worker_instance_id = instance_id
        stats_path = self.workdir / f"{instance_id}.stats.json"
        log_path = self.workdir / f"{instance_id}.log"
        cmd = [
            sys.executable,
            "-m",
            "benchmarks.s2_executions.worker",
            "--db",
            str(self.db),
            "--worker-id",
            worker_instance_id,
            "--objects-dir",
            str(self.objects_dir),
            "--scratch-dir",
            str(self.scratch_dir),
            "--stats-out",
            str(stats_path),
            "--max-jobs",
            str(max_jobs),
            "--idle-exit",
            str(idle_exit),
            "--poll-ms",
            str(poll_ms),
            "--heartbeat-s",
            str(heartbeat_s),
            "--cancel-poll-ms",
            str(cancel_poll_ms),
            "--synchronous",
            self.synchronous,
            "--mem-limit-mb",
            str(os_limit_mb),
            "--mem-mechanism",
            os_mechanism,
            "--preimport",
            preimport,
        ]
        if die_with_parent:
            cmd.append("--die-with-parent")
        if spawn_child_first is not None:
            cmd += ["--spawn-child-first", str(spawn_child_first)]
        # Limites posées par le conteneur : distinctes (par processus / agrégée), jamais confondues.
        containment = platform_ops.Containment(
            process_memory_limit_mb=os_limit_mb if os_mechanism == "job_process_memory" else None,
            aggregate_memory_limit_mb=os_limit_mb
            if os_mechanism == "job_aggregate_memory"
            else None,
        )
        spawned_at = time.time()
        with log_path.open("wb") as log:
            popen = confine.launch_confined(
                lambda: platform_ops.spawn(cmd, cwd=REPO_ROOT, stdout=log),
                containment,
                platform_ops.resume,
            )
        handle = WorkerHandle(
            worker_instance_id,
            worker_label,
            lifecycle.PopenWorkerLifecycle(popen, containment),
            spawned_at,
            stats_path,
            log_path,
        )
        self.handles.append(handle)
        return handle

    def kill(self, handle: WorkerHandle, reason: str = "supervisor") -> None:
        """Arrêt brutal de tout l'arbre de processus du worker."""
        handle.killed = True
        handle.events.append({"event": "kill", "reason": reason, "t": time.time()})
        try:
            handle.lifecycle.terminate()
            handle.lifecycle.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Un backend doit déjà avoir demandé l'arrêt du périmètre complet.
            # Une seconde demande est idempotente et permet de retenter le nettoyage.
            handle.lifecycle.terminate()
            handle.lifecycle.wait(timeout=5)
        self._release_worker_resources(handle)

    def wait_all(self, timeout: float) -> bool:
        """Attend la fin de tous les workers ; ``False`` si le délai est dépassé."""
        deadline = time.monotonic() + timeout
        for handle in self.handles:
            remaining = deadline - time.monotonic()
            try:
                handle.lifecycle.wait(timeout=max(remaining, 0.01))
            except subprocess.TimeoutExpired:
                return False
            self._release_worker_resources(handle)
        return True

    def stats(self, handle: WorkerHandle) -> dict[str, Any]:
        if handle.stats_path.exists():
            data: dict[str, Any] = json.loads(handle.stats_path.read_text(encoding="utf-8"))
            # Libellé stable pour les rapports, identité technique unique pour la base.
            data["worker_instance_id"] = data.get("worker_id", handle.worker_id)
            data["worker_id"] = handle.worker_label
            return data
        return {}

    # --- surveillance -------------------------------------------------------------
    def start_monitor(self) -> None:
        self._stop.clear()
        self._monitor = threading.Thread(target=self._loop, daemon=True)
        self._monitor.start()

    def stop_monitor(self) -> None:
        self._stop.set()
        if self._monitor is not None:
            self._monitor.join(timeout=5)

    def _loop(self) -> None:
        conn = store.connect(self.db, synchronous=self.synchronous)
        try:
            while not self._stop.wait(self.sample_ms / 1000):
                for handle in list(self.handles):
                    if handle.alive():
                        rss = handle.lifecycle.rss_memory_usage_mb()
                        handle.peak_rss_mb = max(handle.peak_rss_mb, rss)
                        if self.mem_limit_mb and rss > self.mem_limit_mb and not handle.killed:
                            self._enforce_memory(conn, handle, rss)
                    else:
                        self._release_worker_resources(handle)
                        if not self.watch_deaths or handle.handled_death:
                            continue
                        handle.handled_death = True
                        failed = store.force_finish_for_worker(
                            conn,
                            handle.worker_id,
                            "failed",
                            {"code": "orphaned", "detected_by": "process_exit"},
                        )
                        handle.events.append(
                            {"event": "worker_died", "t": time.time(), "jobs_failed": len(failed)}
                        )
        finally:
            conn.close()

    def _release_worker_resources(self, handle: WorkerHandle) -> int:
        """Libère les réservations SQLite uniquement après confirmation de la mort du worker."""
        if self.resource_governor is None or handle.lifecycle.alive():
            return 0
        return self.resource_governor.release_owner(handle.worker_id)

    def _enforce_memory(self, conn: Any, handle: WorkerHandle, rss: float) -> None:
        detected_at = time.time()
        self.kill(handle, reason="memory_watchdog")
        store.force_finish_for_worker(
            conn,
            handle.worker_id,
            "failed",
            {
                "code": "resource.memory_exceeded",
                "mechanism": "rss_watchdog",
                "scope": "somme RSS de l'arbre, échantillonnée",
                "rss_mb": round(rss),
                "limit_mb": self.mem_limit_mb,
            },
        )
        handle.events.append(
            {
                "event": "memory_exceeded",
                "t": detected_at,
                "rss_mb": round(rss, 1),
                "limit_mb": self.mem_limit_mb,
            }
        )

    def close(self) -> None:
        """Arrête la surveillance et tout worker encore vivant."""
        self.stop_monitor()
        for handle in self.handles:
            if handle.alive():
                self.kill(handle, reason="cleanup")
            self._release_worker_resources(handle)
            handle.lifecycle.close()
