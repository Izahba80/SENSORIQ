"""Scénarios du spike S2 : chacun répond à une question posée par ADR-007."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import random
import subprocess
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psutil
from benchmarks.s2_executions import limits, objects, platform_ops, store
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor
from benchmarks.s2_executions.submission import SubmissionService
from benchmarks.s2_executions.supervisor import Supervisor

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Sizing:
    """Paramètres d'un run. Les valeurs « quick » servent au test de fumée, pas aux décisions."""

    name: str
    claim_jobs: int
    workers: int
    sync_modes: tuple[str, ...]
    heartbeat_s: float
    orphan_after_s: float
    sweep_s: float
    cancel_runs: int
    cancel_grace_s: float
    mem_limit_mb: int
    spike_mb: int
    sample_ms_list: tuple[int, ...]
    os_limit_mb: int
    spawn_runs: int
    duckdb_rows: int = 6_000_000
    duckdb_limit_mb: int = 64
    duckdb_watchdog_mb: int = 400


QUICK = Sizing("quick", 240, 4, ("NORMAL",), 0.25, 1.0, 0.2, 3, 0.8, 200, 500, (50, 250), 600, 4)
FULL = Sizing(
    "full",
    2000,
    4,
    ("NORMAL", "FULL"),
    0.5,
    2.0,
    0.25,
    8,
    1.0,
    400,
    1500,
    (50, 100, 250),
    1024,
    15,
    duckdb_rows=40_000_000,
    duckdb_limit_mb=256,
    duckdb_watchdog_mb=900,
)


class Run:
    """Contexte partagé par les scénarios d'un même run."""

    def __init__(
        self, workdir: Path, sizing: Sizing, submission_budget_bytes: int | None = None
    ) -> None:
        self.workdir = workdir
        self.sizing = sizing
        # Les appels autonomes (notamment les tests) figent aussi un budget à la création.
        self.submission_budget_bytes = (
            int(psutil.virtual_memory().available * 0.60)
            if submission_budget_bytes is None
            else submission_budget_bytes
        )

    def submit(
        self,
        conn: Any,
        kind: str,
        params: dict[str, Any] | None = None,
        *,
        priority: int = 0,
    ) -> str:
        """Soumet une tâche avec le budget unique du run."""
        return SubmissionService(conn, self.submission_budget_bytes).submit(
            kind, params, priority=priority
        )

    def new_supervisor(self, db: Path, workdir: Path, **kwargs: Any) -> Supervisor:
        """Crée un superviseur utilisant le budget mémoire figé pour ce run."""
        return Supervisor(
            db,
            workdir,
            memory_budget_bytes=self.submission_budget_bytes,
            memory_max_heavy=2,
            **kwargs,
        )

    def fresh(self, name: str, synchronous: str = "NORMAL") -> tuple[Path, Path]:
        """Dossier de travail et base neuve pour un scénario."""
        directory = self.workdir / name
        directory.mkdir(parents=True, exist_ok=True)
        db = directory / "queue.db"
        store.init_db(db, synchronous=synchronous)
        return db, directory


def percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)

    def pct(p: float) -> float:
        return ordered[min(len(ordered) - 1, round(p / 100 * (len(ordered) - 1)))]

    return {
        "n": float(len(ordered)),
        "p50": round(pct(50), 3),
        "p95": round(pct(95), 3),
        "p99": round(pct(99), 3),
        "max": round(ordered[-1], 3),
    }


def wait_for(predicate: Callable[[], bool], timeout: float, step: float = 0.01) -> float | None:
    """Durée d'attente avant que ``predicate`` soit vraie, ou ``None`` si le délai est dépassé."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if predicate():
            return time.monotonic() - started
        time.sleep(step)
    return None


def _state(conn: Any, job: str) -> str:
    return str(store.get(conn, job)["state"])


def _is_state(conn: Any, job: str, *states: str) -> Callable[[], bool]:
    """Prédicat « l'exécution est dans l'un de ces états » (évite les lambdas dans les boucles)."""
    wanted = frozenset(states)
    return lambda: _state(conn, job) in wanted


def _forced_ready(conn: Any, job: str, pid_file: Path) -> Callable[[], bool]:
    return lambda: pid_file.exists() and _state(conn, job) == "running"


def _exited(handle: Any) -> Callable[[], bool]:
    return lambda: bool(not handle.lifecycle.alive())


def _all_gone(pids: dict[str, Any]) -> Callable[[], bool]:
    return lambda: _gone(pids.get("worker")) and _gone(pids.get("child"))


def _gone(pid: int | None) -> bool:
    """Vrai uniquement si le PID n'existe plus ; un zombie compte encore comme présent."""
    if pid is None:
        return True
    try:
        psutil.Process(pid)
    except psutil.NoSuchProcess:
        return True
    return False


def _result(conn: Any, workdir: Path, job: str) -> dict[str, Any] | None:
    """Résultat publié d'une exécution, lu via le pointeur en base (jamais un fichier partagé)."""
    sha = store.get(conn, job)["result_sha256"]
    return objects.read_json(workdir / "objects", sha) if sha else None


def _simulate_unsafe_takeover_for_fencing_scenario(
    conn: Any, job: str, *, stale_before: float
) -> bool:
    """Simule uniquement le fencing adversarial ; ce n'est pas une reprise de production."""
    cur = conn.execute(
        "UPDATE execution SET state='queued', worker_id=NULL, heartbeat_at=NULL,"
        " started_at=NULL, result_sha256=NULL,"
        " error=? WHERE id=? AND state='running' AND heartbeat_at < ?",
        (
            json.dumps({"code": "orphaned", "requeued": True, "test_only": True}),
            job,
            stale_before,
        ),
    )
    return cur.rowcount == 1


def _worker_label(supervisor: Supervisor, worker_instance_id: str | None) -> str | None:
    """Traduit l'identité interne persistée en libellé lisible pour les rapports."""
    if worker_instance_id is None:
        return None
    return next(
        (
            handle.worker_label
            for handle in supervisor.handles
            if handle.worker_id == worker_instance_id
        ),
        worker_instance_id,
    )


def _available(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def _read_json(path: Path) -> dict[str, Any] | None:
    if path.exists():
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return data
    return None


# --- 1. Prise en charge atomique et contention SQLite ----------------------------------
def claim_contention(run: Run) -> dict[str, Any]:
    """1 « API » qui enfile + N workers qui prennent, battements et progression en parallèle."""
    out: dict[str, Any] = {}
    sz = run.sizing
    for sync in sz.sync_modes:
        db, wd = run.fresh(f"claim-{sync.lower()}", sync)
        rng = random.Random(42)  # noqa: S311  (données de test, non cryptographique)
        with contextlib.closing(store.connect(db, synchronous=sync)) as conn:
            first = sz.claim_jobs // 2
            for _ in range(first):
                run.submit(conn, "noop", {"progress_updates": 3}, priority=rng.randint(0, 2))
            sup = run.new_supervisor(db, wd, synchronous=sync)
            try:
                initial_workers = sup.start_pool(sz.workers, worker_prefix="w", idle_exit=1.5)
                for _ in range(sz.claim_jobs - first):  # l'« API » continue d'enfiler
                    run.submit(conn, "noop", {"progress_updates": 3}, priority=rng.randint(0, 2))
                    time.sleep(0.002)
                finished = sup.wait_all(timeout=180)
                stats = [sup.stats(h) for h in sup.handles]
                exit_codes = [h.lifecycle.returncode for h in initial_workers]
                admission_snapshot = sup.resource_governor.snapshot()
            finally:
                sup.close()
            rows = conn.execute(
                "SELECT state, claim_count, created_at, finished_at FROM execution"
            ).fetchall()
            run_logs = conn.execute("SELECT count(*) FROM run_log").fetchone()[0]
        states = Counter(r["state"] for r in rows)
        done = [r["finished_at"] for r in rows if r["finished_at"]]
        duration = (max(done) - min(r["created_at"] for r in rows)) if done else None
        latencies = [x for s in stats for x in s.get("claim_ms", [])]
        out[sync] = {
            "jobs": len(rows),
            "states": dict(states),
            "double_claims": sum(1 for r in rows if r["claim_count"] > 1),
            "never_claimed": sum(1 for r in rows if r["claim_count"] == 0),
            "run_log_rows": run_logs,
            "duration_s": round(duration, 3) if duration else None,
            "jobs_per_s": round(len(rows) / duration, 1) if duration else None,
            "claim_ms": percentiles(latencies),
            "busy_errors": sum(s.get("busy_errors", 0) for s in stats),
            "per_worker_jobs": {
                s["worker_id"]: sum(s.get("outcomes", {}).values()) for s in stats if s
            },
            "workers_finished": finished,
            "workers_exit_codes": exit_codes,
            "reservations_after_cleanup": admission_snapshot["reserved_bytes"],
            "heavy_after_cleanup": admission_snapshot["active_heavy"],
        }
    return {"by_sync": out}


# --- 2. Orphelins, battement de cœur, reprise et « fencing » -----------------------------
def zombie_fencing(run: Run) -> dict[str, Any]:
    """Zombie : worker silencieux déclaré orphelin, repris par la tentative 2, puis qui se réveille.

    Séquence exacte demandée par la revue : la tentative 1 reprend APRÈS que la tentative 2 a
    produit et publié son résultat ; le résultat de la tentative 2 doit rester intact.
    """
    sz = run.sizing
    db, wd = run.fresh("orphan-zombie")
    with contextlib.closing(store.connect(db)) as conn:
        silent_s = sz.orphan_after_s + 3 * sz.sweep_s + 1.5
        job = run.submit(conn, "silent", {"seconds": silent_s})
        sup = run.new_supervisor(db, wd)
        try:
            zombie = sup.spawn("w-z1", heartbeat_s=sz.heartbeat_s, idle_exit=1.0, max_jobs=1)
            wait_for(_is_state(conn, job, "running"), 20)
            takeover_simulated = False
            deadline = time.time() + silent_s + 10
            while time.time() < deadline and not takeover_simulated:
                now = time.time()
                takeover_simulated = _simulate_unsafe_takeover_for_fencing_scenario(
                    conn, job, stale_before=now - sz.orphan_after_s
                )
                time.sleep(sz.sweep_s)
            sup.spawn("w-z2", heartbeat_s=sz.heartbeat_s, idle_exit=1.0, max_jobs=1)
            wait_for(_is_state(conn, job, *store.TERMINAL_STATES), 15)
            zombie_still_asleep = zombie.lifecycle.alive()
            second_result = _result(conn, wd, job)  # résultat de la tentative 2, avant le réveil
            wait_for(_exited(zombie), silent_s + 15)  # le zombie se réveille et tente de publier
            zombie_stats = sup.stats(zombie)
        finally:
            sup.close()
        row = store.get(conn, job)
        final_result = _result(conn, wd, job)
        return {
            "takeover_simulated_for_fencing_only": takeover_simulated,
            "zombie_was_asleep_when_attempt2_finished": zombie_still_asleep,
            "zombie_outcomes": zombie_stats.get("outcomes"),
            "final_state": row["state"],
            "claim_count": row["claim_count"],
            "finished_by": _worker_label(sup, row["worker_id"]),
            "finished_by_instance_id": row["worker_id"],
            "result_of_attempt2": second_result,
            "final_result": final_result,
            "result_intact": second_result is not None and final_result == second_result,
            "objects_in_store": objects.count_objects(wd / "objects"),
            "scratch_files_left": sum(1 for f in (wd / "scratch").rglob("*") if f.is_file()),
        }


def orphans(run: Run) -> dict[str, Any]:
    sz = run.sizing
    out: dict[str, Any] = {}

    # (a) détection par battement de cœur seul (le superviseur ne regarde pas les processus)
    db, wd = run.fresh("orphan-heartbeat")
    with contextlib.closing(store.connect(db)) as conn:
        job = run.submit(conn, "blocks", {"n_blocks": 5000, "block_ms": 50})
        sup = run.new_supervisor(db, wd)
        try:
            handle = sup.spawn("w-a", heartbeat_s=sz.heartbeat_s, idle_exit=0)
            if wait_for(_is_state(conn, job, "running"), 20) is None:
                return {"error": "le worker n'a jamais démarré (voir les journaux)"}
            time.sleep(sz.heartbeat_s * 2.5)
            killed_at = time.time()
            sup.kill(handle, "test")
            detected: float | None = None
            deadline = time.time() + sz.orphan_after_s + 10
            while time.time() < deadline:
                now = time.time()
                swept = store.sweep_orphans(conn, stale_before=now - sz.orphan_after_s, now=now)
                if job in swept:
                    detected = time.time() - killed_at
                    break
                time.sleep(sz.sweep_s)
        finally:
            sup.close()
        row = store.get(conn, job)
        out["heartbeat_only"] = {
            "detect_s": round(detected, 3) if detected else None,
            "threshold_s": sz.orphan_after_s,
            "sweep_s": sz.sweep_s,
            "heartbeat_s": sz.heartbeat_s,
            "final_state": row["state"],
            "error": row["error"],
        }

    # (b) détection immédiate par surveillance des processus (voie rapide en local)
    db, wd = run.fresh("orphan-fastpath")
    with contextlib.closing(store.connect(db)) as conn:
        job = run.submit(conn, "blocks", {"n_blocks": 5000, "block_ms": 50})
        sup = run.new_supervisor(db, wd, sample_ms=50, watch_deaths=True)
        try:
            sup.start_monitor()
            handle = sup.spawn("w-b", heartbeat_s=sz.heartbeat_s, idle_exit=0)
            wait_for(_is_state(conn, job, "running"), 20)
            time.sleep(sz.heartbeat_s * 2.5)
            killed_at = time.time()
            sup.kill(handle, "test")
            detected_ok = wait_for(_is_state(conn, job, "failed"), 10) is not None
            detect_s = time.time() - killed_at
        finally:
            sup.close()
        out["process_exit_watch"] = {
            "detect_s": round(detect_s, 3) if detected_ok else None,
            "sample_ms": 50,
            "final_state": _state(conn, job),
            "error": store.get(conn, job)["error"],
        }

    # (c) worker tué : le heartbeat périmé échoue la tâche, sans relance implicite.
    db, wd = run.fresh("orphan-no-auto-requeue")
    with contextlib.closing(store.connect(db)) as conn:
        job = run.submit(conn, "blocks", {"n_blocks": 40, "block_ms": 50})
        sup = run.new_supervisor(db, wd)
        try:
            first = sup.spawn("w-c1", heartbeat_s=sz.heartbeat_s, idle_exit=0)
            wait_for(_is_state(conn, job, "running"), 20)
            time.sleep(0.5)
            sup.kill(first, "test")
            detected = False
            deadline = time.time() + sz.orphan_after_s + 10
            while time.time() < deadline and not detected:
                now = time.time()
                detected = job in store.sweep_orphans(
                    conn, stale_before=now - sz.orphan_after_s, now=now
                )
                time.sleep(sz.sweep_s)
        finally:
            sup.close()
        row = store.get(conn, job)
        out["no_automatic_requeue_after_worker_exit"] = {
            "detected": detected,
            "requeued": False,
            "final_state": row["state"],
            "claim_count": row["claim_count"],
            "worker_id_retained_for_diagnostics": row["worker_id"] is not None,
        }

    out["zombie_fencing"] = zombie_fencing(run)
    return out


# --- 3. Annulation coopérative puis arrêt forcé -----------------------------------------
def cancellation(run: Run) -> dict[str, Any]:
    sz = run.sizing
    out: dict[str, Any] = {}

    db, wd = run.fresh("cancel-cooperative")
    latencies: list[float] = []
    with contextlib.closing(store.connect(db)) as conn:
        sup = run.new_supervisor(db, wd)
        try:
            for index in range(sz.cancel_runs):
                sup.spawn(f"w-coop-{index}", idle_exit=0, cancel_poll_ms=100)
                job = run.submit(conn, "blocks", {"n_blocks": 5000, "block_ms": 50})
                if wait_for(_is_state(conn, job, "running"), 20) is None:
                    break
                time.sleep(0.3)
                requested_at = time.time()
                store.request_cancel(conn, job)
                if wait_for(_is_state(conn, job, "cancelled"), 10) is not None:
                    latencies.append(time.time() - requested_at)
                if not sup.wait_all(timeout=10):
                    break
        finally:
            sup.close()
    out["cooperative"] = {
        "cancel_poll_ms": 100,
        "block_ms": 50,
        "latency_s": percentiles(latencies),
    }

    forced: list[dict[str, Any]] = []
    for i in range(max(1, sz.cancel_runs // 2)):
        db, wd = run.fresh(f"cancel-forced-{i}")
        pid_file = wd / "pids.json"
        with contextlib.closing(store.connect(db)) as conn:
            job = run.submit(
                conn,
                "ignore_cancel",
                {"seconds": 120, "spawn_child": True, "pid_file": str(pid_file)},
            )
            sup = run.new_supervisor(db, wd)
            try:
                handle = sup.spawn("w-forced", idle_exit=0)
                wait_for(_forced_ready(conn, job, pid_file), 20)
                pids = _read_json(pid_file) or {}
                started_at = time.time()
                store.request_cancel(conn, job)
                time.sleep(sz.cancel_grace_s)  # délai de grâce : la tâche ne réagit pas
                still_running = _state(conn, job) == "running"
                if still_running:
                    sup.kill(handle, "cancel_grace_expired")
                    store.force_finish_for_worker(
                        conn, handle.worker_id, "cancelled", {"code": "cancelled.forced"}
                    )
                total = time.time() - started_at
                gone_after = wait_for(_all_gone(pids), 5)
            finally:
                sup.close()
            forced.append(
                {
                    "total_s": round(total, 3),
                    "grace_s": sz.cancel_grace_s,
                    "was_still_running_after_grace": still_running,
                    "final_state": _state(conn, job),
                    "tree_gone_after_s": round(gone_after, 3) if gone_after is not None else None,
                    "leftover_processes": int(not _gone(pids.get("worker")))
                    + int(not _gone(pids.get("child"))),
                }
            )
    out["forced"] = forced
    return out


# --- 4. Mémoire : garde-fou RSS du superviseur -------------------------------------------
def memory_watchdog(run: Run) -> dict[str, Any]:
    sz = run.sizing
    out: dict[str, Any] = {"limit_mb": sz.mem_limit_mb, "runs": []}
    for kind in ("mem_hog", "mem_spike"):
        for sample_ms in sz.sample_ms_list:
            db, wd = run.fresh(f"mem-{kind}-{sample_ms}")
            params: dict[str, Any] = (
                {"chunk_mb": 32, "delay_ms": 20, "max_mb": sz.spike_mb}
                if kind == "mem_hog"
                else {"mb": sz.spike_mb, "hold_s": 3.0}
            )
            with contextlib.closing(store.connect(db)) as conn:
                job = run.submit(conn, kind, params)
                sup = run.new_supervisor(
                    db, wd, sample_ms=sample_ms, mem_limit_mb=sz.mem_limit_mb, watch_deaths=True
                )
                try:
                    sup.start_monitor()
                    handle = sup.spawn("w-mem", max_jobs=1, idle_exit=0)
                    wait_for(_is_state(conn, job, *store.TERMINAL_STATES), 90)
                finally:
                    sup.close()
                row = store.get(conn, job)
                event = next((e for e in handle.events if e["event"] == "memory_exceeded"), None)
                out["runs"].append(
                    {
                        "kind": kind,
                        "sample_ms": sample_ms,
                        "final_state": row["state"],
                        "error": json.loads(row["error"]) if row["error"] else None,
                        "rss_at_detection_mb": event["rss_mb"] if event else None,
                        "overshoot_mb": round(event["rss_mb"] - sz.mem_limit_mb, 1)
                        if event
                        else None,
                        "time_to_detect_s": round(event["t"] - row["started_at"], 3)
                        if event
                        else None,
                    }
                )
    return out


# --- 5. Mémoire : limites posées par le système (RLIMIT_AS / Job Object) -----------------
def memory_os_limit(run: Run) -> dict[str, Any]:
    sz = run.sizing
    mechanism = "job_process_memory" if sys.platform == "win32" else "rlimit_as"
    libs = ["python"] + [lib for lib in ("numpy", "duckdb") if _available(lib)]
    out: dict[str, Any] = {
        "mechanism": mechanism,
        "semantics": limits.MECHANISMS[mechanism],
        "limit_mb": sz.os_limit_mb,
        "cgroup": platform_ops.cgroup_probe(),
        "runs": [],
    }
    for lib in libs:
        for case, mb in (("under", int(sz.os_limit_mb * 0.3)), ("over", int(sz.os_limit_mb * 1.5))):
            db, wd = run.fresh(f"osmem-{lib}-{case}")
            with contextlib.closing(store.connect(db)) as conn:
                job = run.submit(conn, "probe_alloc", {"lib": lib, "mb": mb})
                sup = run.new_supervisor(db, wd)
                try:
                    handle = sup.spawn(
                        "w-os",
                        max_jobs=1,
                        idle_exit=0,
                        os_limit_mb=sz.os_limit_mb,
                        os_mechanism=mechanism,
                    )
                    wait_for(_exited(handle), 90)
                finally:
                    sup.close()
                result = _result(conn, wd, job)
                row = store.get(conn, job)
                out["runs"].append(
                    {
                        "lib": lib,
                        "case": case,
                        "mb": mb,
                        "outcome": result["outcome"] if result else "process_died",
                        "detail": (result or {}).get("detail"),
                        "worker_exit_code": handle.lifecycle.returncode,
                        "job_state": row["state"],
                        "job_error": row["error"],
                    }
                )
    return out


# --- 5 ter. Que borne réellement chaque mécanisme mémoire ? -------------------------------
def memory_limit_semantics(run: Run) -> dict[str, Any]:
    """Un worker lance 2 fils de 0,6 L chacun (somme 1,2 L) : qui est borné, et par quoi ?

    Une limite PAR PROCESSUS laisse passer l'arbre ; une limite AGRÉGÉE ou le garde-fou RSS
    le borne.
    """
    sz = run.sizing
    limit = sz.os_limit_mb
    child_mb = int(limit * 0.6)
    mechanisms = (
        ["none", "job_process_memory", "job_aggregate_memory", "rss_watchdog"]
        if sys.platform == "win32"
        else ["none", "rlimit_as", "rss_watchdog"]
    )
    out: dict[str, Any] = {
        "limit_mb": limit,
        "children": 2,
        "child_mb": child_mb,
        "tree_total_mb": 2 * child_mb,
        "runs": [],
    }
    for mech in mechanisms:
        os_mech = mech if mech not in ("none", "rss_watchdog") else "none"
        db, wd = run.fresh(f"semantics-{mech}")
        with contextlib.closing(store.connect(db)) as conn:
            job = run.submit(
                conn,
                "tree_alloc",
                {"children": 2, "child_mb": child_mb, "hold_s": 1.5, "stagger_s": 0.5},
            )
            sup = run.new_supervisor(
                db,
                wd,
                sample_ms=50,
                mem_limit_mb=limit if mech == "rss_watchdog" else None,
                watch_deaths=True,
            )
            try:
                sup.start_monitor()
                handle = sup.spawn(
                    "w-sem",
                    max_jobs=1,
                    idle_exit=0,
                    os_limit_mb=limit if os_mech != "none" else 0,
                    os_mechanism=os_mech,
                )
                wait_for(_is_state(conn, job, *store.TERMINAL_STATES), 90)
            finally:
                sup.close()
            row = store.get(conn, job)
            outcomes = (_result(conn, wd, job) or {}).get("outcomes", [])
            killed = any(e["event"] == "memory_exceeded" for e in handle.events)
            out["runs"].append(
                {
                    "mechanism": mech,
                    "declared": limits.MECHANISMS.get(mech),
                    "job_state": row["state"],
                    "child_outcomes": outcomes,
                    "killed_by_watchdog": killed,
                    "tree_bounded": killed
                    or row["state"] == "failed"
                    or any(o != "ok" for o in outcomes),
                    "peak_tree_rss_mb": round(handle.peak_rss_mb, 1),
                }
            )
    return out


# --- 5 bis. Mémoire : le budget propre de DuckDB tient-il, avec le garde-fou en filet ? ---
def duckdb_budget(run: Run) -> dict[str, Any]:
    sz = run.sizing
    if not _available("duckdb"):
        return {"skipped": "duckdb absent"}
    db, wd = run.fresh("duckdb-budget")
    spill = wd / "spill"
    spill.mkdir(exist_ok=True)
    with contextlib.closing(store.connect(db)) as conn:
        job = run.submit(
            conn,
            "duckdb_bounded",
            {"rows": sz.duckdb_rows, "memory_limit_mb": sz.duckdb_limit_mb, "temp_dir": str(spill)},
        )
        sup = run.new_supervisor(
            db, wd, sample_ms=50, mem_limit_mb=sz.duckdb_watchdog_mb, watch_deaths=True
        )
        try:
            sup.start_monitor()
            handle = sup.spawn("w-duck", max_jobs=1, idle_exit=0)
            wait_for(_is_state(conn, job, *store.TERMINAL_STATES), 240)
        finally:
            sup.close()
        row = store.get(conn, job)
        result = _result(conn, wd, job) or {}
        spilled = sum(f.stat().st_size for f in spill.rglob("*") if f.is_file())
        return {
            "rows": sz.duckdb_rows,
            "duckdb_limit_mb": sz.duckdb_limit_mb,
            "watchdog_limit_mb": sz.duckdb_watchdog_mb,
            "job_state": row["state"],
            "job_error": row["error"],
            "result_correct": result.get("correct"),
            "peak_rss_mb": round(handle.peak_rss_mb, 1),
            "killed_by_watchdog": any(e["event"] == "memory_exceeded" for e in handle.events),
            "spill_left_mb": round(spilled / (1024 * 1024), 1),
        }


# --- 5 quater. Admission globale : budget mémoire et plafond de tâches lourdes -------------
def memory_admission(run: Run) -> dict[str, Any]:
    """Trois demandes lourdes partagent un budget transactionnel SQLite.

    Le budget de départ est volontairement synthétique (1 000 Mio) : ce scénario vérifie
    l'arbitrage et la concurrence entre clients SQLite, pas la mémoire physique de l'hôte.
    """
    db, _ = run.fresh("memory-admission")
    available_bytes = 1_000 * 1024 * 1024
    estimate_bytes = 200 * 1024 * 1024
    governor = SQLiteResourceGovernor(db, available_bytes, budget_fraction=0.60, max_heavy=2)
    first = governor.acquire(estimate_bytes, heavy=True, owner_id="memory-admission-1")
    second = governor.acquire(estimate_bytes, heavy=True, owner_id="memory-admission-2")
    third_entered = threading.Event()
    third_release = threading.Event()
    third_wait_s: list[float] = []
    third_error: list[str] = []

    def request_third() -> None:
        started = time.monotonic()
        try:
            with SQLiteResourceGovernor(
                db, available_bytes, budget_fraction=0.60, max_heavy=2
            ).acquire(
                estimate_bytes,
                heavy=True,
                timeout=5,
                owner_id="memory-admission-3",
            ):
                third_wait_s.append(time.monotonic() - started)
                third_entered.set()
                third_release.wait(5)
        except Exception as exc:
            third_error.append(type(exc).__name__)
            third_entered.set()

    thread = threading.Thread(target=request_third, name="s2-memory-admission-third")
    thread.start()
    blocked_before_release = not third_entered.wait(0.15)
    before_release = governor.snapshot()
    first.release()
    admitted_after_release = third_entered.wait(2)
    after_release = governor.snapshot()
    third_release.set()
    second.release()
    thread.join(timeout=5)
    final_state = governor.snapshot()

    return {
        "available_memory_mb_synthetic": 1_000,
        "budget_fraction": 0.60,
        "budget_mb": round(governor.budget_bytes / (1024 * 1024), 1),
        "heavy_limit": 2,
        "each_estimate_mb": 200,
        "third_blocked_while_two_heavy_active": blocked_before_release,
        "active_heavy_before_release": before_release["active_heavy"],
        "third_admitted_after_first_release": admitted_after_release and not third_error,
        "third_wait_s": round(third_wait_s[0], 3) if third_wait_s else None,
        "active_heavy_after_admission": after_release["active_heavy"],
        "errors": third_error,
        "thread_finished": not thread.is_alive(),
        "reservations_after_cleanup": final_state["reserved_bytes"],
        "heavy_after_cleanup": final_state["active_heavy"],
    }


# --- 6. Mort du superviseur : les workers doivent mourir avec lui ------------------------
def parent_death(run: Run) -> dict[str, Any]:
    """Mesure séparément la mort des workers et de leurs descendants après perte du superviseur."""
    db, wd = run.fresh("parent-death")
    pids_file = wd / "stub-pids.json"
    stub = subprocess.Popen(  # noqa: S603  (commande construite ici, sans entrée externe)
        [
            sys.executable,
            "-m",
            "benchmarks.s2_executions.stub_supervisor",
            "--db",
            str(db),
            "--workdir",
            str(wd),
            "--pids-out",
            str(pids_file),
        ],
        cwd=REPO_ROOT,
        **platform_ops.popen_kwargs(),
    )
    workers: list[int] = []
    descendants: list[int] = []
    try:
        if wait_for(pids_file.exists, 30) is None:
            return {"error": "le faux superviseur n'a pas démarré"}
        stub_data = _read_json(pids_file) or {}
        workers = [int(pid) for pid in stub_data.get("workers", [])]
        child_pid_files = [Path(p) for p in stub_data.get("child_pid_files", [])]
        if len(workers) != 2 or len(child_pid_files) != 2:
            return {"error": "le faux superviseur n'a pas publié les PID attendus"}
        if wait_for(lambda: all(path.exists() for path in child_pid_files), 30) is None:
            return {"error": "les workers n'ont pas tous lancé leur processus descendant"}
        for path in child_pid_files:
            child_pid = (_read_json(path) or {}).get("child")
            if child_pid is not None:
                descendants.append(int(child_pid))
        if len(descendants) != 2:
            return {"error": "les PID des processus descendants sont incomplets"}

        with contextlib.closing(store.connect(db)) as conn:
            running_wait_s = wait_for(
                lambda: store.counts(conn).get("running", 0) >= 2,
                20,
            )
            if running_wait_s is None:
                return {
                    "error": ("les deux workers n'étaient pas actifs avant la mort du superviseur")
                }
            psutil.Process(stub.pid).kill()  # arrêt brutal, sans nettoyage possible
            stub.wait(timeout=10)
            workers_gone_after_s = wait_for(
                lambda: all(_gone(pid) for pid in workers),
                10,
            )
            descendants_gone_after_s = wait_for(
                lambda: all(_gone(pid) for pid in descendants),
                3,
            )
            workers_gone = workers_gone_after_s is not None
            descendants_gone = descendants_gone_after_s is not None
            stale = store.sweep_orphans(conn, stale_before=time.time() + 1, now=time.time())
        return {
            "workers": len(workers),
            "descendants": len(descendants),
            "workers_gone_after_s": (
                round(workers_gone_after_s, 3) if workers_gone_after_s is not None else None
            ),
            "workers_gone": workers_gone,
            "descendants_gone_after_s": (
                round(descendants_gone_after_s, 3) if descendants_gone_after_s is not None else None
            ),
            "descendants_gone": descendants_gone,
            "leftover_worker_pids": [pid for pid in workers if not _gone(pid)],
            "leftover_descendant_pids": [pid for pid in descendants if not _gone(pid)],
            "jobs_recovered_by_sweep": len(stale),
        }
    finally:
        with contextlib.suppress(Exception):
            psutil.Process(stub.pid).kill()
        # Le scénario est aussi responsable du nettoyage de ses propres processus de test.
        for pid in [*workers, *descendants]:
            with contextlib.suppress(Exception):
                proc = psutil.Process(pid)
                if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                    proc.kill()


# --- 7. Coût de démarrage d'un worker (pool ou processus par exécution ?) ---------------
def spawn_latency(run: Run) -> dict[str, Any]:
    sz = run.sizing
    combos = [""]
    if _available("numpy"):
        combos.append("numpy")
    if _available("numpy") and _available("duckdb"):
        combos.append("numpy,duckdb")
    out: dict[str, Any] = {}
    for combo in combos:
        samples: list[float] = []
        for i in range(sz.spawn_runs):
            db, wd = run.fresh(f"spawn-{combo.replace(',', '+') or 'bare'}-{i}")
            with contextlib.closing(store.connect(db)) as conn:
                run.submit(conn, "noop")
            sup = run.new_supervisor(db, wd)
            try:
                handle = sup.spawn(f"w{i}", max_jobs=1, idle_exit=5, preimport=combo)
                handle.lifecycle.wait(timeout=60)
                stats = sup.stats(handle)
            finally:
                sup.close()
            if stats.get("ready_at"):
                samples.append(stats["ready_at"] - handle.spawned_at)
        out[combo or "bare"] = percentiles(samples)
    return out


SCENARIOS: dict[str, Callable[[Run], dict[str, Any]]] = {
    "claim_contention": claim_contention,
    "orphans": orphans,
    "cancellation": cancellation,
    "memory_watchdog": memory_watchdog,
    "memory_os_limit": memory_os_limit,
    "memory_limit_semantics": memory_limit_semantics,
    "duckdb_budget": duckdb_budget,
    "memory_admission": memory_admission,
    "parent_death": parent_death,
    "spawn_latency": spawn_latency,
}
