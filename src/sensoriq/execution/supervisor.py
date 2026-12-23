"""Superviseur du spike S2 : lance les workers, les confine, surveille mémoire et décès."""

from __future__ import annotations

import contextlib
import json
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil  # type: ignore[import-untyped]

from sensoriq.execution import lifecycle, store
from sensoriq.execution.popen_worker_backend import PopenWorkerBackend
from sensoriq.execution.resource_governor import SQLiteResourceGovernor
from sensoriq.execution.worker_backend import WorkerLaunchSpec

if TYPE_CHECKING:
    from sensoriq.execution.worker_backend import WorkerBackend


EXECUTION_PACKAGE_ROOT = Path(__file__).resolve().parents[2]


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
    reservations_released: bool = False
    pool_slot: int | None = None
    events: list[dict[str, Any]] = field(default_factory=list)
    memory_usage_source: str = "process_tree_rss"
    generation_id: str | None = None
    supervisor_unit_name: str | None = None
    unit_name: str | None = None
    control_group: str | None = None
    main_pid: int = field(init=False)

    def __post_init__(self) -> None:
        # Capture MainPID once: a stopped/unloaded systemd unit can no longer
        # answer lifecycle.pid, but the handle must retain the worker identity.
        self.main_pid = self.lifecycle.pid
        if (self.generation_id is None) != (self.supervisor_unit_name is None):
            raise ValueError("generation_id et supervisor_unit_name doivent être fournis ensemble")
        if self.generation_id is not None:
            if len(self.generation_id) != 32 or any(
                character not in "0123456789abcdef" for character in self.generation_id
            ):
                raise ValueError("generation_id doit être un UUID hexadécimal de 32 caractères")
            expected_owner = f"sensoriq-supervisor-{self.generation_id}.service"
            if self.supervisor_unit_name != expected_owner:
                raise ValueError("supervisor_unit_name ne correspond pas à generation_id")
        if (self.unit_name is None) != (self.control_group is None):
            raise ValueError("unit_name et control_group doivent être fournis ensemble")
        if self.unit_name is not None:
            if self.generation_id is None:
                raise ValueError("une unité worker exige une identité de génération")
            expected_worker = f"sensoriq-worker-{self.generation_id}-{self.worker_id}.service"
            if self.unit_name != expected_worker:
                raise ValueError("unit_name worker incohérent avec generation_id et worker_uuid")
            if not isinstance(self.control_group, str) or not self.control_group.startswith("/"):
                raise ValueError("ControlGroup worker invalide")

    @property
    def peak_memory_mb(self) -> float:
        """Backend-neutral peak memory; peak_rss_mb remains for wire compatibility."""
        return self.peak_rss_mb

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
    return float(total / (1024 * 1024))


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
        memory_budget_bytes: int | None = None,
        memory_max_heavy: int = 2,
        worker_backend: WorkerBackend | None = None,
        generation_id: str | None = None,
        supervisor_unit_name: str | None = None,
    ) -> None:
        if (generation_id is None) != (supervisor_unit_name is None):
            raise ValueError("generation_id et supervisor_unit_name doivent être fournis ensemble")
        if generation_id is not None:
            if (
                not isinstance(generation_id, str)
                or len(generation_id) != 32
                or any(character not in "0123456789abcdef" for character in generation_id)
            ):
                raise ValueError("generation_id doit être un UUID hexadécimal de 32 caractères")
            if supervisor_unit_name != f"sensoriq-supervisor-{generation_id}.service":
                raise ValueError("supervisor_unit_name ne correspond pas à generation_id")
        self.generation_id = generation_id
        self.supervisor_unit_name = supervisor_unit_name
        # Worker processes run from the installed package root. All queue/work paths
        # remain absolute and independent of the caller's working directory.
        self.db = Path(db).expanduser().absolute()
        self.workdir = Path(workdir).expanduser().absolute()
        self.objects_dir = workdir / "objects"
        self.scratch_dir = workdir / "scratch"
        for directory in (workdir, self.objects_dir, self.scratch_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.sample_ms = sample_ms
        # Garde-fou RSS : somme échantillonnée de l'arbre, arrêt APRÈS détection (voir limits.py).
        self.mem_limit_mb = mem_limit_mb
        self.watch_deaths = watch_deaths
        self.synchronous = synchronous
        if memory_budget_bytes is not None and (
            type(memory_budget_bytes) is not int or memory_budget_bytes <= 0
        ):
            raise ValueError("memory_budget_bytes doit être un entier strictement positif")
        self.memory_budget_bytes = memory_budget_bytes
        self.memory_max_heavy = memory_max_heavy
        # Popen/containment remains the default on every platform unless a backend is injected.
        self.worker_backend = worker_backend or PopenWorkerBackend()
        if type(memory_max_heavy) is not int or memory_max_heavy < 0:
            raise ValueError("memory_max_heavy doit être un entier positif ou nul")
        self.resource_governor = (
            SQLiteResourceGovernor(
                db,
                memory_budget_bytes,
                budget_fraction=1.0,
                max_heavy=memory_max_heavy,
            )
            if memory_budget_bytes is not None
            else None
        )
        self.handles: list[WorkerHandle] = []
        self._pool_size = 0
        self._pool_prefix = ""
        self._pool_spawn_kwargs: dict[str, Any] = {}
        self._pool_slots: dict[int, WorkerHandle | None] = {}
        self._pool_generations: dict[int, int] = {}
        self._pool_no_progress_failures: dict[int, int] = {}
        self._pool_drained_since: float | None = None
        self._stop = threading.Event()
        self._monitor: threading.Thread | None = None
        self._monitor_ready = threading.Event()
        self._monitor_error: str | None = None

    def spawn(
        self,
        worker_id: str,
        *,
        max_jobs: int = 1,
        idle_exit: float = 2.0,
        admission_timeout_s: float = 300.0,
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
        if self.memory_budget_bytes is not None and max_jobs != 1:
            raise ValueError("l'admission mémoire exige exactement une tâche par processus worker")
        if max_jobs < 0:
            raise ValueError("max_jobs doit être positif ou nul")
        if admission_timeout_s < 0:
            raise ValueError("admission_timeout_s doit être positif ou nul")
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
            "sensoriq.execution.worker",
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
        ]
        # The worker parser already defaults --preimport to ""; omit the option
        # when no imports are requested so systemd receives no empty argv entry.
        if preimport:
            cmd += ["--preimport", preimport]
        if self.memory_budget_bytes is not None:
            cmd += [
                "--memory-budget-bytes",
                str(self.memory_budget_bytes),
                "--memory-max-heavy",
                str(self.memory_max_heavy),
                "--admission-timeout-s",
                str(admission_timeout_s),
            ]
        if die_with_parent:
            cmd.append("--die-with-parent")
        if spawn_child_first is not None:
            cmd += ["--spawn-child-first", str(spawn_child_first)]
        launch_spec = WorkerLaunchSpec(
            worker_id=worker_instance_id,
            worker_label=worker_label,
            command=tuple(cmd),
            cwd=EXECUTION_PACKAGE_ROOT,
            stats_path=stats_path,
            log_path=log_path,
            os_limit_mb=os_limit_mb,
            os_mechanism=os_mechanism,
        )
        spawned_at = time.time()
        worker_lifecycle = self.worker_backend.launch(launch_spec)
        unit_name = getattr(worker_lifecycle, "unit_name", None)
        control_group = getattr(worker_lifecycle, "control_group", None)
        expected_supervisor = getattr(worker_lifecycle, "expected_supervisor_unit", None)
        metadata_error: str | None = None
        if (unit_name is None) != (control_group is None):
            metadata_error = "le backend worker a fourni une identité systemd incomplète"
        elif unit_name is not None:
            expected_unit = f"sensoriq-worker-{self.generation_id}-{worker_instance_id}.service"
            if self.generation_id is None or self.supervisor_unit_name is None:
                metadata_error = "un worker systemd exige l'identité de son superviseur"
            elif unit_name != expected_unit:
                metadata_error = "unit_name worker incohérent avec generation_id et worker_uuid"
            elif expected_supervisor != self.supervisor_unit_name:
                metadata_error = "unité propriétaire worker différente du superviseur attendu"
        if metadata_error is not None:
            try:
                worker_lifecycle.terminate()
                if not worker_lifecycle.wait_for_empty(timeout=5):
                    raise TimeoutError("cgroup worker non vidé après rejet de son identité")
                worker_lifecycle.close()
            except Exception as cleanup_error:
                raise RuntimeError(
                    f"{metadata_error}; nettoyage du worker démarré non confirmé"
                ) from cleanup_error
            raise RuntimeError(metadata_error)
        handle = WorkerHandle(
            worker_instance_id,
            worker_label,
            worker_lifecycle,
            spawned_at,
            stats_path,
            log_path,
            memory_usage_source=getattr(
                worker_lifecycle,
                "memory_usage_source",
                "process_tree_rss",
            ),
            generation_id=self.generation_id,
            supervisor_unit_name=self.supervisor_unit_name,
            unit_name=unit_name,
            control_group=control_group,
        )
        self.handles.append(handle)
        return handle

    def _release_reservations_after_death(self, handle: WorkerHandle) -> None:
        """Libère les réservations uniquement après mort du root et confinement vide."""
        if handle.reservations_released:
            return
        if handle.lifecycle.alive():
            raise RuntimeError("impossible de libérer les réservations d'un worker vivant")
        active = handle.lifecycle.active_processes()
        if type(active) is not int or active != 0:
            if active < 0:
                raise lifecycle.ContainmentStateError(
                    f"état du confinement inconnu pour {handle.worker_id}"
                )
            raise lifecycle.ContainmentNotEmptyError(
                f"{active} processus encore actifs pour {handle.worker_id}"
            )
        if self.resource_governor is not None:
            released = self.resource_governor.release_owner(handle.worker_id)
            handle.events.append(
                {"event": "reservations_released", "t": time.time(), "leases": released}
            )
        handle.reservations_released = True

    def _fail_unfinished_jobs(self, handle: WorkerHandle, code: str) -> list[str]:
        """Finalise les seules exécutions encore running après mort confirmée du worker."""
        with store.connect(self.db, synchronous=self.synchronous) as conn:
            return store.force_finish_for_worker(
                conn,
                handle.worker_id,
                "failed",
                {"code": code, "detected_by": "supervisor"},
            )

    def kill(self, handle: WorkerHandle, reason: str = "supervisor") -> None:
        """Arrête le worker puis exige la preuve que son confinement est vide."""
        if not handle.alive():
            active = handle.lifecycle.active_processes()
            if type(active) is not int or active < 0:
                raise lifecycle.ContainmentStateError(
                    f"état du confinement inconnu pour {handle.worker_id}"
                )
            if active == 0:
                # Ne pas signaler un PGID vide : il pourrait avoir été réutilisé par l'OS.
                handle.killed = True
                handle.events.append(
                    {"event": "kill", "reason": reason, "t": time.time(), "already_empty": True}
                )
                self._release_reservations_after_death(handle)
                return
        handle.killed = True
        handle.events.append({"event": "kill", "reason": reason, "t": time.time()})
        try:
            handle.lifecycle.terminate()
            # Keep wait() for backends that reap their root process. Only the
            # backend-declared unavailable-status case may fall back to containment.
            with contextlib.suppress(lifecycle.WorkerExitStatusUnavailableError):
                try:
                    handle.lifecycle.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    handle.lifecycle.terminate()
                    handle.lifecycle.wait(timeout=5)
            if not handle.lifecycle.wait_for_empty(timeout=5):
                raise TimeoutError("le confinement contient encore des processus après l'arrêt")
            self._release_reservations_after_death(handle)
        except Exception as exc:
            handle.events.append(
                {
                    "event": "containment_cleanup_failed",
                    "t": time.time(),
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            raise RuntimeError(f"arrêt non confirmé pour le worker {handle.worker_id}") from exc

    def start_pool(
        self,
        worker_count: int,
        *,
        worker_prefix: str = "pool",
        **spawn_kwargs: Any,
    ) -> list[WorkerHandle]:
        """Démarre un pool de workers ponctuels ; wait_all() remplace les processus terminés.

        L'appelant doit avoir terminé ses soumissions avant wait_all(). Les remplacements sont
        créés par le thread appelant (jamais par le monitor), pour respecter PDEATHSIG Linux.
        """
        if type(worker_count) is not int or worker_count <= 0:
            raise ValueError("worker_count doit être un entier strictement positif")
        if self._pool_size:
            raise RuntimeError("un pool est déjà configuré")
        if not worker_prefix.strip():
            raise ValueError("worker_prefix doit être non vide")
        requested_max_jobs = spawn_kwargs.pop("max_jobs", 1)
        if requested_max_jobs != 1:
            raise ValueError("un pool d'admission mémoire exige une tâche par processus")
        self._pool_size = worker_count
        self._pool_prefix = worker_prefix
        self._pool_spawn_kwargs = dict(spawn_kwargs)
        self._pool_slots = dict.fromkeys(range(worker_count))
        self._pool_no_progress_failures = dict.fromkeys(range(worker_count), 0)
        initial: list[WorkerHandle] = []
        for slot in range(worker_count):
            initial.append(self._spawn_pool_worker(slot))
        return initial

    def _spawn_pool_worker(self, slot: int) -> WorkerHandle:
        generation = self._pool_generations.get(slot, 0) + 1
        self._pool_generations[slot] = generation
        handle = self.spawn(
            f"{self._pool_prefix}-{slot}-g{generation}",
            max_jobs=1,
            **self._pool_spawn_kwargs,
        )
        handle.pool_slot = slot
        self._pool_slots[slot] = handle
        return handle

    def _reap_pool_worker(self, handle: WorkerHandle) -> None:
        """Nettoie un worker mort, échoue tout reste running, puis libère son propriétaire."""
        if handle.lifecycle.alive():
            raise RuntimeError("récolte impossible : worker encore vivant")
        active = handle.lifecycle.active_processes()
        if type(active) is not int or active < 0:
            raise lifecycle.ContainmentStateError(
                f"état du confinement inconnu pour {handle.worker_id}"
            )
        if active > 0:
            self.kill(handle, reason="pool_worker_exit_cleanup")
        else:
            self._release_reservations_after_death(handle)
        failed = self._fail_unfinished_jobs(handle, "orphaned")
        handle.handled_death = True
        if failed:
            handle.events.append(
                {"event": "worker_died", "t": time.time(), "jobs_failed": len(failed)}
            )

    def _worker_has_claimed_execution(self, handle: WorkerHandle) -> bool:
        """Détecte un vrai progrès même si le worker a crashé avant d'écrire ses stats."""
        with store.connect(self.db, synchronous=self.synchronous) as conn:
            row = conn.execute(
                "SELECT 1 FROM execution WHERE worker_id = ? LIMIT 1",
                (handle.worker_id,),
            ).fetchone()
        return row is not None

    def _wait_pool(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        drain_grace = max(1.0, float(self._pool_spawn_kwargs.get("idle_exit", 2.0)) + 0.5)
        while True:
            with store.connect(self.db, synchronous=self.synchronous) as conn:
                counts_before_reap = store.counts(conn)
            queued_before_reap = counts_before_reap.get("queued", 0) > 0

            for slot, handle in list(self._pool_slots.items()):
                if handle is not None and not handle.lifecycle.alive():
                    self._reap_pool_worker(handle)
                    if queued_before_reap and not self._worker_has_claimed_execution(handle):
                        failures = self._pool_no_progress_failures.get(slot, 0) + 1
                        self._pool_no_progress_failures[slot] = failures
                        handle.events.append(
                            {
                                "event": "pool_worker_no_progress",
                                "t": time.time(),
                                "consecutive_failures": failures,
                            }
                        )
                        if failures >= 3:
                            raise RuntimeError(
                                f"le slot {slot} a échoué trois fois sans réclamer de tâche"
                            )
                    else:
                        self._pool_no_progress_failures[slot] = 0
                    self._pool_slots[slot] = None

            with store.connect(self.db, synchronous=self.synchronous) as conn:
                counts = store.counts(conn)
            queued = counts.get("queued", 0)
            running = counts.get("running", 0)

            if queued > 0:
                self._pool_drained_since = None
                for slot, handle in list(self._pool_slots.items()):
                    if handle is None:
                        self._spawn_pool_worker(slot)
            elif running == 0:
                active_handles = [
                    handle for handle in self._pool_slots.values() if handle is not None
                ]
                if not active_handles:
                    return True
                if self._pool_drained_since is None:
                    self._pool_drained_since = time.monotonic()
                if time.monotonic() - self._pool_drained_since >= drain_grace:
                    for slot, handle in list(self._pool_slots.items()):
                        if handle is None:
                            continue
                        if handle.lifecycle.alive():
                            self.kill(handle, reason="pool_drained")
                        self._reap_pool_worker(handle)
                        self._pool_slots[slot] = None
                    return True

            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)

    def wait_all(self, timeout: float) -> bool:
        """Attend les workers et confirme la vidange/libération de leurs ressources."""
        if self._pool_size:
            return self._wait_pool(timeout)
        deadline = time.monotonic() + timeout
        for handle in self.handles:
            remaining = max(0.0, deadline - time.monotonic())
            try:
                handle.lifecycle.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                return False
            remaining = max(0.0, deadline - time.monotonic())
            if not handle.lifecycle.wait_for_empty(timeout=remaining):
                return False
            self._release_reservations_after_death(handle)
            self._fail_unfinished_jobs(handle, "orphaned")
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
    @property
    def monitor_error(self) -> str | None:
        """Dernière erreur du thread de surveillance, exposée au superviseur appelant."""
        return self._monitor_error

    def start_monitor(self) -> None:
        if self._monitor is not None and self._monitor.is_alive():
            raise RuntimeError("le thread de surveillance est déjà actif")
        self._stop.clear()
        self._monitor_ready.clear()
        self._monitor_error = None
        self._monitor = threading.Thread(target=self._loop, daemon=True)
        self._monitor.start()
        if not self._monitor_ready.wait(timeout=10):
            self._stop.set()
            self._monitor.join(timeout=5)
            raise RuntimeError("le thread de surveillance n'a pas confirmé son démarrage")
        if self._monitor_error is not None:
            raise RuntimeError(f"échec du démarrage de la surveillance : {self._monitor_error}")

    def stop_monitor(self, timeout: float = 5) -> None:
        self._stop.set()
        if self._monitor is not None:
            self._monitor.join(timeout=timeout)
            if self._monitor.is_alive():
                self._monitor_error = self._monitor_error or "monitor_stop_timeout"
                raise RuntimeError("le thread de surveillance ne s'est pas arrêté")
        if self._monitor_error is not None:
            raise RuntimeError(f"le thread de surveillance a échoué : {self._monitor_error}")

    def _loop(self) -> None:
        conn = None
        try:
            conn = store.connect(self.db, synchronous=self.synchronous)
            self._monitor_ready.set()
            while not self._stop.wait(self.sample_ms / 1000):
                for handle in list(self.handles):
                    if handle.alive():
                        memory_mb = handle.lifecycle.memory_usage_mb()
                        handle.peak_rss_mb = max(handle.peak_rss_mb, memory_mb)
                        if (
                            self.mem_limit_mb
                            and memory_mb > self.mem_limit_mb
                            and not handle.killed
                        ):
                            self._enforce_memory(conn, handle, memory_mb)
                    elif self.watch_deaths and not handle.handled_death:
                        active = handle.lifecycle.active_processes()
                        if type(active) is not int or active < 0:
                            raise lifecycle.ContainmentStateError(
                                f"état du confinement inconnu pour {handle.worker_id}"
                            )
                        if active > 0:
                            # Le root est déjà mort : ne finaliser qu'après le nettoyage
                            # des membres encore présents dans le conteneur.
                            self.kill(handle, reason="root_exit_containment_cleanup")
                        self._release_reservations_after_death(handle)
                        failed = store.force_finish_for_worker(
                            conn,
                            handle.worker_id,
                            "failed",
                            {"code": "orphaned", "detected_by": "process_exit"},
                        )
                        handle.handled_death = True
                        handle.events.append(
                            {"event": "worker_died", "t": time.time(), "jobs_failed": len(failed)}
                        )
        except Exception as exc:
            self._monitor_error = f"{type(exc).__name__}: {exc}"
        finally:
            self._monitor_ready.set()
            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    self._monitor_error = self._monitor_error or (f"{type(exc).__name__}: {exc}")

    def _enforce_memory(self, conn: Any, handle: WorkerHandle, memory_mb: float) -> None:
        detected_at = time.time()
        self.kill(handle, reason="memory_watchdog")
        process_tree_rss = handle.memory_usage_source == "process_tree_rss"
        mechanism = "rss_watchdog" if process_tree_rss else "cgroup_memory_watchdog"
        scope = (
            "somme RSS de l'arbre, échantillonnée"
            if process_tree_rss
            else "mémoire courante du cgroup worker (memory.current)"
        )
        metadata: dict[str, Any] = {
            "code": "resource.memory_exceeded",
            "mechanism": mechanism,
            "scope": scope,
            "memory_mb": round(memory_mb),
            "memory_source": handle.memory_usage_source,
            "limit_mb": self.mem_limit_mb,
        }
        if process_tree_rss:
            metadata["rss_mb"] = round(memory_mb)
        store.force_finish_for_worker(
            conn,
            handle.worker_id,
            "failed",
            metadata,
        )
        event: dict[str, Any] = {
            "event": "memory_exceeded",
            "t": detected_at,
            "memory_mb": round(memory_mb, 1),
            "memory_source": handle.memory_usage_source,
            "limit_mb": self.mem_limit_mb,
        }
        if process_tree_rss:
            event["rss_mb"] = round(memory_mb, 1)
        handle.events.append(event)

    def close(self) -> None:
        """Arrête la surveillance et libère uniquement les backends prouvés vides."""
        errors: list[Exception] = []
        try:
            self.stop_monitor()
        except Exception as exc:
            if self._monitor is not None and self._monitor.is_alive():
                # Ne pas libérer les backends pendant qu'un monitor peut encore les utiliser.
                raise RuntimeError(
                    "fermeture suspendue : le thread de surveillance est actif"
                ) from exc
            errors.append(exc)

        for handle in self.handles:
            try:
                if handle.alive():
                    self.kill(handle, reason="cleanup")
                else:
                    active = handle.lifecycle.active_processes()
                    if type(active) is not int or active < 0:
                        raise lifecycle.ContainmentStateError(
                            f"état du confinement inconnu pour {handle.worker_id}"
                        )
                    if active > 0:
                        self.kill(handle, reason="cleanup_after_root_exit")
                    else:
                        self._release_reservations_after_death(handle)
                self._fail_unfinished_jobs(handle, "worker_stopped")
                active = handle.lifecycle.active_processes()
                if active != 0:
                    if active < 0:
                        raise lifecycle.ContainmentStateError(
                            f"état du confinement inconnu pour {handle.worker_id}"
                        )
                    raise lifecycle.ContainmentNotEmptyError(
                        f"{active} processus encore actifs pour {handle.worker_id}"
                    )
                handle.lifecycle.close()
            except Exception as exc:
                handle.events.append(
                    {
                        "event": "close_failed",
                        "t": time.time(),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                errors.append(exc)

        if errors:
            raise RuntimeError(
                f"fermeture incomplète du superviseur : {len(errors)} erreur(s)"
            ) from errors[0]
