"""Worker du spike S2 : prend des exécutions dans la file SQLite et les traite.

Lancé par le superviseur : ``python -m benchmarks.s2_executions.worker --db ... --worker-id ...``

Règle de propriété : un worker n'agit sur une exécution que tant qu'il en est le propriétaire
(même worker, même tentative, état ``running``). Dès qu'il constate la perte de propriété, il
interrompt le travail, ne publie RIEN et n'essaie pas de changer l'état de l'exécution.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil
from benchmarks.s2_executions import objects, platform_ops, store
from benchmarks.s2_executions.readiness import ReadinessMessage, encode_message
from benchmarks.s2_executions.readiness_transport import send_readiness
from benchmarks.s2_executions.resource_governor import (
    ResourceAdmissionCancelledError,
    SQLiteResourceGovernor,
)
from benchmarks.s2_executions.supervisor_identity import worker_unit_name
from benchmarks.s2_executions.tasks import TASKS, Cancelled, OwnershipLost, TaskContext

HEARTBEAT_MAX_CONSECUTIVE_ERRORS = 3
HEARTBEAT_STARTUP_TIMEOUT_S = 10.0
HEARTBEAT_STOP_TIMEOUT_S = 10.0


class Heartbeat(threading.Thread):
    """Renouvelle le battement de cœur et signale toute perte de garantie de propriété.

    Le premier heartbeat est envoyé avant de déclarer le thread prêt. Les erreurs SQLite
    transitoires sont retentées, mais une série d'erreurs persistantes fait échouer fermé
    l'exécution. Une tâche ne doit jamais démarrer sans readiness confirmée.
    """

    def __init__(
        self, db: str, exec_id: str, worker_id: str, attempt: int, interval: float, sync: str
    ) -> None:
        super().__init__(daemon=True)
        self._args = (db, exec_id, worker_id, attempt, sync)
        self._interval = interval
        self._stop_event = threading.Event()
        self.ready_event = threading.Event()
        self.paused = threading.Event()
        self.lost_event = threading.Event()
        self.failure_reason: str | None = None

    def _fail(self, reason: str) -> None:
        if self.failure_reason is None:
            self.failure_reason = reason
        self.lost_event.set()

    def wait_ready(self, timeout: float = HEARTBEAT_STARTUP_TIMEOUT_S) -> bool:
        """Attend la connexion et le premier heartbeat ; False en cas d'échec ou de délai."""
        if not self.ready_event.wait(timeout):
            self._fail("heartbeat_startup_timeout")
            return False
        return not self.lost_event.is_set()

    def run(self) -> None:
        db, exec_id, worker_id, attempt, sync = self._args
        conn: sqlite3.Connection | None = None
        try:
            conn = store.connect(db, synchronous=sync)
            # Vérifier immédiatement la propriété : ne pas attendre le premier intervalle.
            if not store.heartbeat(conn, exec_id, worker_id, attempt):
                self._fail("ownership_lost_at_startup")
                return
            self.ready_event.set()

            consecutive_errors = 0
            while not self._stop_event.wait(self._interval):
                if self.paused.is_set():
                    continue
                try:
                    owned = store.heartbeat(conn, exec_id, worker_id, attempt)
                except sqlite3.OperationalError as exc:
                    consecutive_errors += 1
                    if consecutive_errors >= HEARTBEAT_MAX_CONSECUTIVE_ERRORS:
                        self._fail(f"heartbeat_operational_error_limit:{type(exc).__name__}")
                        return
                    continue
                except sqlite3.Error as exc:
                    self._fail(f"heartbeat_sqlite_error:{type(exc).__name__}")
                    return

                if not owned:
                    self._fail("ownership_lost")
                    return
                consecutive_errors = 0
        except sqlite3.Error as exc:
            self._fail(f"heartbeat_sqlite_error:{type(exc).__name__}")
        except Exception as exc:
            self._fail(f"heartbeat_unexpected_error:{type(exc).__name__}")
        finally:
            self.ready_event.set()
            if conn is not None:
                try:
                    conn.close()
                except Exception as exc:
                    self._fail(f"heartbeat_connection_close_failed:{type(exc).__name__}")

    def stop(self, timeout: float = HEARTBEAT_STOP_TIMEOUT_S) -> bool:
        """Demande l'arrêt et confirme que le thread a effectivement terminé."""
        self._stop_event.set()
        self.join(timeout=timeout)
        stopped = not self.is_alive()
        if not stopped:
            self._fail("heartbeat_stop_timeout")
        return stopped


class CancelPoller:
    """Lit l'indicateur d'annulation en base, au plus une fois par ``interval`` secondes."""

    def __init__(self, conn: sqlite3.Connection, exec_id: str, interval: float) -> None:
        self._conn = conn
        self._exec_id = exec_id
        self._interval = interval
        self._last = 0.0
        self._value = False

    def __call__(self) -> bool:
        now = time.monotonic()
        if not self._value and now - self._last >= self._interval:
            self._last = now
            self._value = store.is_cancel_requested(self._conn, self._exec_id)
        return self._value


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="s2-worker")
    p.add_argument("--db", required=True)
    p.add_argument("--worker-id", required=True)
    p.add_argument("--objects-dir", required=True)
    p.add_argument("--scratch-dir", required=True)
    p.add_argument("--stats-out", required=True)
    p.add_argument("--max-jobs", type=int, default=0, help="0 = illimité hors admission mémoire")
    p.add_argument("--memory-budget-bytes", type=int, default=0)
    p.add_argument("--memory-max-heavy", type=int, default=2)
    p.add_argument("--admission-timeout-s", type=float, default=300.0)
    p.add_argument("--idle-exit", type=float, default=2.0, help="quitter après N s sans travail")
    p.add_argument("--poll-ms", type=int, default=20)
    p.add_argument("--heartbeat-s", type=float, default=0.5)
    p.add_argument("--cancel-poll-ms", type=int, default=100)
    p.add_argument("--synchronous", default="NORMAL")
    p.add_argument("--mem-limit-mb", type=int, default=0)
    p.add_argument(
        "--mem-mechanism",
        default="none",
        choices=["none", "rlimit_as", "job_process_memory", "job_aggregate_memory"],
        help="seul rlimit_as est posé par le worker ; les job_* le sont par le superviseur",
    )
    p.add_argument("--preimport", default="")
    p.add_argument("--die-with-parent", action="store_true")
    p.add_argument("--readiness-generation-id")
    p.add_argument("--readiness-worker-uuid")
    p.add_argument("--readiness-worker-unit")
    p.add_argument("--readiness-instance-id")
    p.add_argument("--readiness-socket")
    p.add_argument("--readiness-token-file")
    p.add_argument(
        "--spawn-child-first",
        default="",
        help="(test) lance un fils AVANT toute autre action et écrit ses pid dans ce fichier",
    )
    return p.parse_args(argv)


_READINESS_FIELDS = (
    "readiness_generation_id",
    "readiness_worker_uuid",
    "readiness_worker_unit",
    "readiness_instance_id",
    "readiness_socket",
    "readiness_token_file",
)


def _validate_readiness_configuration(args: argparse.Namespace) -> bool:
    """Require an all-or-nothing, generation-bound systemd readiness configuration."""
    values = [getattr(args, field, None) for field in _READINESS_FIELDS]
    if all(value is None for value in values):
        return False
    if any(not isinstance(value, str) or not value for value in values):
        raise ValueError("les six paramètres readiness doivent être fournis ensemble")
    if args.readiness_worker_uuid != args.worker_id:
        raise ValueError("readiness_worker_uuid doit correspondre à worker_id")
    try:
        canonical_unit = worker_unit_name(
            args.readiness_generation_id,
            args.readiness_worker_uuid,
        )
    except ValueError as error:
        raise ValueError(f"identité readiness invalide: {error}") from error
    if args.readiness_worker_unit != canonical_unit:
        raise ValueError("readiness_worker_unit ne correspond pas à la génération et au worker")
    if not Path(args.readiness_socket).is_absolute():
        raise ValueError("readiness_socket doit être un chemin absolu")
    if not Path(args.readiness_token_file).is_absolute():
        raise ValueError("readiness_token_file doit être un chemin absolu")
    return True


def _read_and_unlink_readiness_token(token_file: str) -> str:
    """Read a one-shot token from a private, owner-only file and unlink it safely."""
    if not sys.platform.startswith("linux") or not hasattr(os, "geteuid"):
        raise RuntimeError("le fichier de jeton readiness systemd requiert Linux")
    path = Path(token_file)
    try:
        parent_info = path.parent.lstat()
        if (
            not stat.S_ISDIR(parent_info.st_mode)
            or stat.S_ISLNK(parent_info.st_mode)
            or parent_info.st_uid != os.geteuid()
            or stat.S_IMODE(parent_info.st_mode) != 0o700
        ):
            raise RuntimeError("le répertoire du jeton readiness n'est pas privé")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(path, flags)
        try:
            file_info = os.fstat(descriptor)
            if (
                not stat.S_ISREG(file_info.st_mode)
                or file_info.st_uid != os.geteuid()
                or stat.S_IMODE(file_info.st_mode) != 0o600
            ):
                raise RuntimeError("le fichier du jeton readiness n'est pas privé")
            token_bytes = os.read(descriptor, 513)
            if not token_bytes or len(token_bytes) > 512:
                raise RuntimeError("taille du jeton readiness invalide")
        finally:
            os.close(descriptor)
        current_info = path.lstat()
        if (current_info.st_dev, current_info.st_ino) != (
            file_info.st_dev,
            file_info.st_ino,
        ):
            raise RuntimeError("le fichier du jeton readiness a été remplacé")
        path.unlink()
    except OSError as error:
        raise RuntimeError(f"lecture/suppression du jeton readiness impossible: {error}") from error
    try:
        token = token_bytes.decode("ascii")
    except UnicodeDecodeError as error:
        raise RuntimeError("le jeton readiness doit être ASCII") from error
    if not token or any(ord(character) < 33 or ord(character) > 126 for character in token):
        raise RuntimeError("contenu du jeton readiness invalide")
    return token


def _send_systemd_readiness(args: argparse.Namespace) -> None:
    """Publish v3 only after worker initialization and before the first queue claim."""
    token = _read_and_unlink_readiness_token(args.readiness_token_file)
    message = ReadinessMessage(
        generation_id=args.readiness_generation_id,
        worker_uuid=args.readiness_worker_uuid,
        instance_id=args.readiness_instance_id,
        token=token,
        worker_pid=os.getpid(),
        worker_unit=args.readiness_worker_unit,
    )
    send_readiness(args.readiness_socket, encode_message(message))


def _spawn_child_first(pid_file: str) -> None:
    """Crochet de test : un fils créé dès la 1re instruction doit être confiné lui aussi."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    Path(pid_file).write_text(
        json.dumps({"worker": os.getpid(), "child": child.pid}), encoding="utf-8"
    )


def _require_parent_death_protection(enabled: bool) -> None:
    """Échoue fermé sous Linux si la protection noyau demandée n'a pas été installée.

    Sur Windows, le Job Object assure la terminaison à la fermeture du superviseur.
    Sur macOS, PR_SET_PDEATHSIG n'existe pas : le mécanisme Linux n'est donc pas requis.
    """
    if enabled and sys.platform.startswith("linux") and not platform_ops.die_with_parent():
        raise RuntimeError("impossible d'installer PR_SET_PDEATHSIG pour ce worker")


def _measure_worker_baseline_rss_bytes() -> int:
    """Mesure le RSS du worker après ses préimports, avant toute réclamation de tâche."""
    rss = psutil.Process().memory_info().rss
    if type(rss) is not int or rss <= 0:
        raise RuntimeError("mesure RSS de base du worker invalide")
    return rss


def run_claim(
    args: argparse.Namespace,
    conn: sqlite3.Connection,
    claim: store.Claim,
    governor: SQLiteResourceGovernor | None = None,
    worker_baseline_bytes: int = 0,
) -> str:
    """Exécute une tâche après admission et renvoie son issue.

    Une réservation SQLite reste attachée à l'instance du worker. Elle n'est jamais libérée
    ici : le superviseur attend la mort du processus et la vidange du confinement avant
    d'appeler release_owner().
    """
    if type(worker_baseline_bytes) is not int or worker_baseline_bytes < 0:
        raise ValueError("worker_baseline_bytes doit être un entier positif ou nul")
    worker_id = args.worker_id
    scratch = objects.scratch_dir(Path(args.scratch_dir), claim.id, claim.attempt)
    scratch.mkdir(parents=True, exist_ok=True)
    beat = Heartbeat(
        args.db, claim.id, worker_id, claim.attempt, args.heartbeat_s, args.synchronous
    )
    beat.start()
    cancel_requested = CancelPoller(conn, claim.id, args.cancel_poll_ms / 1000)

    def progress(value: float) -> None:
        if not store.set_progress(conn, claim.id, worker_id, claim.attempt, value):
            beat._fail("progress_write_rejected")
            raise OwnershipLost

    def should_cancel() -> bool:
        return beat.lost_event.is_set() or cancel_requested()

    ctx = TaskContext(
        attempt=claim.attempt,
        progress=progress,
        should_cancel=should_cancel,
        pause_heartbeat=lambda flag: beat.paused.set() if flag else beat.paused.clear(),
        result_path=scratch / "result.json",
        owned=lambda: not beat.lost_event.is_set(),
    )
    state: str
    error: dict[str, Any] | None = None
    try:
        # Aucune admission ni tâche ne commence avant la confirmation du heartbeat.
        if not beat.wait_ready():
            if beat.is_alive() and not beat.stop():
                raise RuntimeError(
                    "heartbeat thread did not stop after startup failure; worker must exit"
                )
            return "lost_ownership"

        try:
            admission_rejected = False
            if governor is not None:
                try:
                    governor.acquire(
                        claim.estimated_bytes + worker_baseline_bytes,
                        heavy=claim.heavy,
                        timeout=args.admission_timeout_s,
                        owner_id=worker_id,
                        cancel_check=should_cancel,
                    )
                except ValueError as exc:
                    state, error = (
                        "failed",
                        {
                            "code": "resource.admission_rejected",
                            "type": type(exc).__name__,
                        },
                    )
                    admission_rejected = True
                # L'objet lease est volontairement abandonné sans release() : le processus
                # unique par tâche doit mourir avant la libération de la réservation durable.

            if not admission_rejected:
                if beat.lost_event.is_set():
                    state = "lost_ownership"
                elif cancel_requested():
                    state, error = "cancelled", {"code": "cancelled.before_run"}
                elif not store.record_run(
                    conn, claim.id, attempt=claim.attempt, worker_id=worker_id
                ):
                    state, error = "failed", {"code": "double_run"}
                else:
                    TASKS[claim.kind](claim.params, ctx)
                    state = "succeeded"
        except ResourceAdmissionCancelledError:
            if beat.lost_event.is_set():
                state = "lost_ownership"
            else:
                state, error = "cancelled", {"code": "cancelled.during_admission"}
        except OwnershipLost:
            state = "lost_ownership"
        except Cancelled:
            state = "lost_ownership" if beat.lost_event.is_set() else "cancelled"
        except TimeoutError as exc:
            state, error = (
                "failed",
                {
                    "code": "resource.admission_timeout",
                    "type": type(exc).__name__,
                },
            )
        except MemoryError:
            state, error = "failed", {"code": "resource.memory_exceeded", "source": "memory_error"}
        except sqlite3.Error as exc:
            state, error = (
                "failed",
                {
                    "code": "resource.admission_error",
                    "type": type(exc).__name__,
                },
            )
        except Exception as exc:
            state, error = "failed", {"code": "task.exception", "type": type(exc).__name__}
        finally:
            if not beat.stop():
                beat._fail("heartbeat_thread_not_stopped")
                raise RuntimeError("heartbeat thread did not stop; worker must exit")

        # Publication uniquement si le worker est (et reste) propriétaire.
        if state == "lost_ownership" or beat.lost_event.is_set():
            return "lost_ownership"
        result_sha: str | None = None
        if state == "succeeded":
            if not store.still_owner(conn, claim.id, worker_id, claim.attempt):
                return "lost_ownership"
            if ctx.result_path.exists():
                result_sha = objects.promote_file(Path(args.objects_dir), ctx.result_path)
        accepted = store.finish(
            conn, claim.id, worker_id, claim.attempt, state, error, result_sha256=result_sha
        )
        if not accepted:
            return "lost_ownership"
        return str(store.get(conn, claim.id)["state"])
    finally:
        if beat.is_alive():
            beat.stop(timeout=0)
        shutil.rmtree(scratch, ignore_errors=True)
        with contextlib.suppress(OSError):
            scratch.parent.rmdir()


def main(argv: list[str] | None = None) -> int:
    args = _parse(argv)
    readiness_enabled = _validate_readiness_configuration(args)
    # Installer la protection avant toute création de processus ou action de travail.
    _require_parent_death_protection(args.die_with_parent)
    if args.spawn_child_first:
        _spawn_child_first(args.spawn_child_first)
    platform_ops.suppress_crash_dialogs()
    if args.mem_limit_mb and args.mem_mechanism == "rlimit_as":
        platform_ops.apply_address_space_limit(args.mem_limit_mb)

    stats: dict[str, Any] = {
        "worker_id": args.worker_id,
        "claim_ms": [],
        "empty_polls": 0,
        "busy_errors": 0,
        "outcomes": {},
        "exit": "idle",
    }
    try:
        for name in filter(None, args.preimport.split(",")):
            importlib.import_module(name)
    except ImportError as exc:
        stats["exit"] = f"preimport_failed: {exc}"
        Path(args.stats_out).write_text(json.dumps(stats), encoding="utf-8")
        return 3

    if args.memory_budget_bytes < 0 or args.memory_max_heavy < 0 or args.admission_timeout_s < 0:
        raise ValueError("configuration d'admission mémoire invalide")
    governor: SQLiteResourceGovernor | None = None
    if args.memory_budget_bytes:
        if args.max_jobs != 1:
            stats["exit"] = "memory_admission_requires_one_job_per_worker"
            Path(args.stats_out).write_text(json.dumps(stats), encoding="utf-8")
            return 4
        try:
            governor = SQLiteResourceGovernor(
                args.db,
                args.memory_budget_bytes,
                budget_fraction=1.0,
                max_heavy=args.memory_max_heavy,
            )
        except Exception as exc:
            stats["exit"] = f"resource_governor_failed: {type(exc).__name__}: {exc}"
            Path(args.stats_out).write_text(json.dumps(stats), encoding="utf-8")
            return 5

    conn = store.connect(args.db, synchronous=args.synchronous)
    worker_baseline_bytes = 0
    if governor is not None:
        try:
            worker_baseline_bytes = _measure_worker_baseline_rss_bytes()
        except (psutil.Error, OSError, RuntimeError) as exc:
            conn.close()
            stats["exit"] = f"worker_baseline_measurement_failed: {type(exc).__name__}: {exc}"
            stats["worker_baseline_rss_bytes"] = None
            Path(args.stats_out).write_text(json.dumps(stats), encoding="utf-8")
            return 6
    stats["worker_baseline_rss_bytes"] = worker_baseline_bytes
    if readiness_enabled:
        _send_systemd_readiness(args)
    stats["ready_at"] = time.time()
    done = 0
    idle_since = time.monotonic()
    try:
        while True:
            started = time.perf_counter()
            try:
                claim = store.claim(conn, args.worker_id)
            except sqlite3.OperationalError:
                stats["busy_errors"] += 1
                time.sleep(args.poll_ms / 1000)
                continue
            elapsed_ms = (time.perf_counter() - started) * 1000
            if claim is None:
                stats["empty_polls"] += 1
                if args.idle_exit and time.monotonic() - idle_since > args.idle_exit:
                    break
                time.sleep(args.poll_ms / 1000)
                continue
            stats["claim_ms"].append(round(elapsed_ms, 3))
            outcome = run_claim(
                args,
                conn,
                claim,
                governor,
                worker_baseline_bytes=worker_baseline_bytes,
            )
            stats["outcomes"][outcome] = stats["outcomes"].get(outcome, 0) + 1
            done += 1
            idle_since = time.monotonic()
            if args.max_jobs and done >= args.max_jobs:
                stats["exit"] = "max_jobs"
                break
    finally:
        conn.close()
        Path(args.stats_out).write_text(json.dumps(stats), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
