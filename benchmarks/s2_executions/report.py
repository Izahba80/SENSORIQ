"""Exécution des scénarios, constats automatiques et rapport JSON du spike S2."""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path
from typing import Any

import psutil
from benchmarks.s2_executions import platform_ops
from benchmarks.s2_executions.limits import MECHANISMS
from benchmarks.s2_executions.scenarios import FULL, QUICK, SCENARIOS, Run, Sizing


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def environment(available_memory_bytes: int) -> dict[str, Any]:
    memory = psutil.virtual_memory()
    return {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "cpu_count": os.cpu_count(),
        "ram_gb": round(memory.total / 2**30, 1),
        "ram_available_gb": round(available_memory_bytes / 2**30, 1),
        "available_memory_bytes_at_start": available_memory_bytes,
        "sqlite": sqlite3.sqlite_version,
        "psutil": _version("psutil"),
        "numpy": _version("numpy"),
        "duckdb": _version("duckdb"),
        "worker_start_mode": platform_ops.START_MODE,
        "cgroup_probe": platform_ops.cgroup_probe(),
    }


def evaluate(scenarios: dict[str, Any], sizing: Sizing) -> list[dict[str, Any]]:
    """Constats automatiques contre les critères provisoires de l'ADR-007."""
    findings: list[dict[str, Any]] = []

    def add(finding_id: str, status: str, detail: Any) -> None:
        findings.append({"id": finding_id, "status": status, "detail": detail})

    def usable(name: str) -> dict[str, Any] | None:
        data = scenarios.get(name)
        if data is None:
            return None
        if "error" in data:
            add(f"{name}.error", "fail", data["error"])
            return None
        return data  # type: ignore[no-any-return]

    claim = usable("claim_contention")
    for sync, r in ((claim or {}).get("by_sync") or {}).items():
        exact = (
            r["double_claims"] == 0
            and r["never_claimed"] == 0
            and r["states"].get("succeeded") == r["jobs"]
            and r["run_log_rows"] == r["jobs"]
        )
        add(f"claim.exactly_once[{sync}]", "pass" if exact else "fail", r["states"])
        p95 = r["claim_ms"].get("p95")
        add(
            f"claim.latency_p95_ms[{sync}]",
            "pass" if p95 is not None and p95 <= 50 else "fail",
            {
                "p95_ms": p95,
                "seuil_ms": 50,
                "jobs_per_s": r["jobs_per_s"],
                "busy_errors": r["busy_errors"],
            },
        )

    orph = usable("orphans")
    if orph:
        a = orph["heartbeat_only"]
        limit = a["threshold_s"] + a["sweep_s"] + a["heartbeat_s"] + 0.5
        ok = a["detect_s"] is not None and a["detect_s"] <= limit and a["final_state"] == "failed"
        add("orphan.heartbeat_detection", "pass" if ok else "fail", {**a, "max_attendu_s": limit})
        b = orph["process_exit_watch"]
        ok = b["detect_s"] is not None and b["detect_s"] <= 1.0 and b["final_state"] == "failed"
        add("orphan.process_exit_detection", "pass" if ok else "fail", b)
        c = orph["requeue_and_resume"]
        ok = c["requeued"] and c["final_state"] == "succeeded" and c["claim_count"] == 2
        add("orphan.requeue_and_resume", "pass" if ok else "fail", c)
        d = orph["zombie_fencing"]
        ok = (
            d["requeued"]
            and (d["zombie_outcomes"] or {}).get("lost_ownership") == 1
            and d["final_state"] == "succeeded"
            and d["claim_count"] == 2
            and d["finished_by"] == "w-z2"
        )
        add("orphan.zombie_fencing", "pass" if ok else "fail", d)
        ok = (
            d["zombie_was_asleep_when_attempt2_finished"]
            and d["result_intact"]
            and d["final_result"] == {"attempt": 2}
            and d["objects_in_store"] == 1
            and d["scratch_files_left"] == 0
        )
        add("orphan.zombie_cannot_replace_result", "pass" if ok else "fail", d)

    cancel = usable("cancellation")
    if cancel:
        lat = cancel["cooperative"]["latency_s"]
        ok = bool(lat) and lat["n"] == sz_runs(sizing) and lat["p95"] <= 0.5
        add("cancel.cooperative_p95_s", "pass" if ok else "fail", {**lat, "seuil_s": 0.5})
        forced = cancel["forced"]
        ok = all(
            f["final_state"] == "cancelled"
            and f["leftover_processes"] == 0
            and f["total_s"] <= f["grace_s"] + 2.0
            for f in forced
        )
        add("cancel.forced_tree_kill", "pass" if ok else "fail", forced)

    mem = usable("memory_watchdog")
    if mem:
        runs = mem["runs"]
        ok = all(
            r["final_state"] == "failed"
            and (r["error"] or {}).get("code") == "resource.memory_exceeded"
            for r in runs
        )
        add("memory.watchdog_clean_failure", "pass" if ok else "fail", runs)
        add(
            "memory.watchdog_overshoot_mb",
            "info",
            {
                f"{r['kind']}@{r['sample_ms']}ms": r["overshoot_mb"]
                for r in runs
                if r["overshoot_mb"] is not None
            },
        )

    osl = usable("memory_os_limit")
    if osl:
        over = [r for r in osl["runs"] if r["case"] == "over"]
        add(
            "memory.os_limit_effective",
            "pass" if over and all(r["outcome"] != "ok" for r in over) else "fail",
            {f"{r['lib']}": r["outcome"] for r in over},
        )
        add(
            "memory.os_limit_usable_with_libs",
            "info",
            {f"{r['lib']}": r["outcome"] for r in osl["runs"] if r["case"] == "under"},
        )

    sem = usable("memory_limit_semantics")
    for item in (sem or {}).get("runs", []):
        mech = item["mechanism"]
        declared = bool(MECHANISMS.get(mech, {}).get("bounds_process_tree", False))
        ok = item["tree_bounded"] == declared
        add(
            f"memory.semantics[{mech}]",
            "pass" if ok else "fail",
            {**item, "attendu_borne": declared},
        )

    duck = usable("duckdb_budget")
    if duck and "skipped" not in duck:
        ok = (
            duck["job_state"] == "succeeded"
            and duck["result_correct"] is True
            and not duck["killed_by_watchdog"]
        )
        add("memory.duckdb_budget_holds", "pass" if ok else "fail", duck)
    elif duck:
        add("memory.duckdb_budget_holds", "skipped", duck["skipped"])

    parent = usable("parent_death")
    if parent:
        workers_ok = (
            parent["workers_gone_after_s"] is not None
            and parent["workers_gone_after_s"] <= 3.0
            and parent["workers_gone"]
            and not parent["leftover_worker_pids"]
        )
        add(
            "parent_death.workers_die_with_supervisor",
            "pass" if workers_ok else "fail",
            parent,
        )
        descendants_gone = parent["descendants_gone"]
        leftover_descendants = parent["leftover_descendant_pids"]
        descendants_ok = descendants_gone and not leftover_descendants
        add(
            "parent_death.descendants_die_with_supervisor",
            "pass" if descendants_ok else "fail",
            {
                "descendants": parent["descendants"],
                "descendants_gone": parent["descendants_gone"],
                "leftover_descendant_pids": parent["leftover_descendant_pids"],
                "note": (
                    "PR_SET_PDEATHSIG tue le worker, mais ne tue pas automatiquement "
                    "ses descendants ; un confinement de groupe noyau est nécessaire."
                ),
            },
        )

    spawn = usable("spawn_latency")
    if spawn:
        add("spawn.latency_s", "info", spawn)

    for name in SCENARIOS:
        if name not in scenarios:
            add(f"{name}", "skipped", "scénario non exécuté")
    return findings


def sz_runs(sizing: Sizing) -> int:
    return sizing.cancel_runs


def run_all(
    names: list[str], sizing: Sizing, workdir: Path, submission_budget_bytes: int
) -> dict[str, Any]:
    run = Run(workdir, sizing, submission_budget_bytes)
    results: dict[str, Any] = {}
    for name in names:
        print(f"[{name}] démarrage ...", file=sys.stderr, flush=True)
        started = time.monotonic()
        try:
            results[name] = SCENARIOS[name](run)
        except Exception as exc:
            results[name] = {"error": f"{type(exc).__name__}: {exc}"}
        results[name]["seconds"] = round(time.monotonic() - started, 1)
        print(f"[{name}] terminé en {results[name]['seconds']} s", file=sys.stderr, flush=True)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.s2_executions",
        description="Spike S2 (T-008) : file d'exécutions, annulation, orphelins, mémoire.",
    )
    parser.add_argument("--scenario", action="append", choices=[*SCENARIOS, "all"])
    parser.add_argument("--quick", action="store_true", help="test de fumée (petites tailles)")
    parser.add_argument("--out", default="s2-report.json", help="fichier du rapport JSON")
    parser.add_argument("--workdir", help="dossier de travail (défaut : dossier temporaire)")
    parser.add_argument("--keep", action="store_true", help="conserver le dossier de travail")
    parser.add_argument("--list", action="store_true", help="liste les scénarios")
    args = parser.parse_args(argv)

    if args.list:
        print("\n".join(SCENARIOS))
        return 0
    names = list(SCENARIOS) if not args.scenario or "all" in args.scenario else args.scenario
    sizing = QUICK if args.quick else FULL
    workdir = Path(args.workdir) if args.workdir else Path(tempfile.mkdtemp(prefix="s2-"))
    workdir.mkdir(parents=True, exist_ok=True)
    available_memory_bytes = psutil.virtual_memory().available
    submission_budget_bytes = int(available_memory_bytes * 0.60)
    try:
        scenarios = run_all(names, sizing, workdir, submission_budget_bytes)
    finally:
        if not args.keep:
            shutil.rmtree(workdir, ignore_errors=True)
    findings = evaluate(scenarios, sizing)
    report = {
        "spike": "S2",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sizing": sizing.name,
        "environment": environment(available_memory_bytes),
        "submission_budget_bytes": submission_budget_bytes,
        "submission_budget_fraction": 0.60,
        "memory_mechanisms": MECHANISMS,
        "scenarios": scenarios,
        "findings": findings,
    }
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print()
    for f in findings:
        print(f"{f['status'].upper():8} {f['id']}")
    failed = [f for f in findings if f["status"] == "fail"]
    print(f"\nRapport : {args.out}  ({len(failed)} constat(s) en échec)")
    return 1 if failed else 0
