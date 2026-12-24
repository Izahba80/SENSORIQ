"""Tâches synthétiques exécutées par les workers du spike S2."""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MB = 1024 * 1024
PAGE = 4096


@dataclass(frozen=True)
class TaskEstimate:
    """Besoin mémoire supplémentaire déclaré avant la soumission d'une tâche."""

    estimated_bytes: int
    heavy: bool

    def __post_init__(self) -> None:
        if type(self.estimated_bytes) is not int:
            raise ValueError("estimated_bytes doit être un entier")
        if self.estimated_bytes < 0:
            raise ValueError("estimated_bytes ne peut pas être négatif")
        if type(self.heavy) is not bool:
            raise ValueError("heavy doit être un booléen")


def _positive_int(params: dict[str, Any], name: str, default: int | None = None) -> int:
    """Lit un entier strictement positif utilisé par une formule d'estimation."""
    value = params.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} doit être un entier strictement positif")
    return value


def estimate_task(kind: str, params: dict[str, Any]) -> TaskEstimate:
    """Estime la mémoire supplémentaire d'une tâche, avant son admission.

    La mémoire permanente de l'interpréteur et du worker est exclue : elle doit être
    mesurée et comptabilisée séparément. Les tâches sans allocation significative
    retournent zéro octet. Les tâches lourdes sont explicitement déclarées ici,
    sans déduction à partir d'un seuil arbitraire.
    """
    if not isinstance(params, dict):
        raise ValueError("params doit être un dictionnaire")

    if kind in {"noop", "blocks", "ignore_cancel", "silent"}:
        return TaskEstimate(estimated_bytes=0, heavy=False)

    if kind == "mem_hog":
        maximum = _positive_int(params, "max_mb", 2000)
        chunk = _positive_int(params, "chunk_mb", 32)
        # La boucle alloue toujours un dernier bloc complet, même si max_mb
        # n'est pas un multiple de chunk_mb.
        chunks = (maximum + chunk - 1) // chunk
        return TaskEstimate(chunks * chunk * MB, heavy=True)

    if kind == "mem_spike":
        size = _positive_int(params, "mb", 1000)
        return TaskEstimate(size * MB, heavy=True)

    if kind == "tree_alloc":
        children = _positive_int(params, "children")
        child_mb = _positive_int(params, "child_mb")
        return TaskEstimate(children * child_mb * MB, heavy=True)

    if kind == "probe_alloc":
        library = params.get("lib")
        if not isinstance(library, str) or not library:
            raise ValueError("lib doit être une chaîne non vide")
        size = _positive_int(params, "mb")
        if library in {"python", "numpy"}:
            return TaskEstimate(size * MB, heavy=True)
        if library == "duckdb":
            # La fixture crée environ size_mb * Mio / 16 lignes avec deux
            # valeurs par ligne ; facteur 2 pour la représentation de travail.
            rows = max(size * MB // 16, 1)
            return TaskEstimate(rows * 32, heavy=True)
        # La tâche consigne unknown_lib sans effectuer d'allocation.
        return TaskEstimate(estimated_bytes=0, heavy=False)

    if kind == "duckdb_bounded":
        _positive_int(params, "rows")
        limit = _positive_int(params, "memory_limit_mb")
        # Il s'agit du plafond interne demandé à DuckDB, pas d'une garantie
        # de plafonnement du RSS complet du processus.
        return TaskEstimate(limit * MB, heavy=True)

    if kind == "import_probe":
        modules = params.get("modules", [])
        if not isinstance(modules, (list, tuple)) or any(
            not isinstance(module, str) or not module for module in modules
        ):
            raise ValueError("modules doit contenir des noms de modules non vides")
        if not modules:
            return TaskEstimate(estimated_bytes=0, heavy=False)
        estimate_mb = _positive_int(params, "estimated_mb")
        return TaskEstimate(estimate_mb * MB, heavy=False)

    raise ValueError(f"tâche inconnue : {kind}")


class Cancelled(Exception):  # noqa: N818  (nom volontairement métier)
    """Levée par une tâche coopérative qui constate la demande d'annulation."""


class OwnershipLost(Exception):  # noqa: N818  (nom volontairement métier)
    """Levée quand le worker constate qu'il n'est plus propriétaire de l'exécution."""


@dataclass
class TaskContext:
    """Ce qu'un module scientifique reçoit du worker (architecture v2.0, §8)."""

    attempt: int
    progress: Callable[[float], None]
    should_cancel: Callable[[], bool]  # vrai aussi quand la propriété est perdue
    pause_heartbeat: Callable[[bool], None]
    result_path: Path  # DANS le scratch propre à la tentative, jamais partagé
    owned: Callable[[], bool] = lambda: True

    def note(self, data: dict[str, Any]) -> None:
        """Dépose le résultat de CETTE tentative dans son scratch (écriture atomique locale)."""
        tmp = self.result_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.result_path)


def _touch(buf: bytearray) -> bytearray:
    """Écrit un octet par page pour que la mémoire soit réellement résidente."""
    for offset in range(0, len(buf), PAGE):
        buf[offset] = 1
    return buf


def noop(params: dict[str, Any], ctx: TaskContext) -> None:
    """Exécution instantanée, avec quelques écritures de progression (charge SQLite)."""
    updates = int(params.get("progress_updates", 0))
    for i in range(updates):
        ctx.progress((i + 1) / updates)


def blocks(params: dict[str, Any], ctx: TaskContext) -> None:
    """Calcul par blocs avec annulation coopérative entre deux blocs (cas nominal)."""
    n_blocks = int(params.get("n_blocks", 100))
    block_s = float(params.get("block_ms", 50)) / 1000
    for i in range(n_blocks):
        if ctx.should_cancel():
            raise Cancelled
        time.sleep(block_s)
        ctx.progress((i + 1) / n_blocks)


_DESCENDANT_TREE_LEAF_CODE = (
    "import json, os, pathlib, sys, time\n"
    "out = pathlib.Path(sys.argv[1])\n"
    "hold = float(sys.argv[2])\n"
    "out.write_text(json.dumps({'pid': os.getpid(), 'ppid': os.getppid()}), encoding='utf-8')\n"
    "time.sleep(hold)\n"
)

_DESCENDANT_TREE_BRANCH_CODE = (
    "import json, os, pathlib, subprocess, sys, time\n"
    "branch_out = pathlib.Path(sys.argv[1])\n"
    "leaf_out = pathlib.Path(sys.argv[2])\n"
    "hold = float(sys.argv[3])\n"
    "leaf = subprocess.Popen(\n"
    "    [sys.executable, '-c', sys.argv[4], str(leaf_out), str(hold)],\n"
    "    start_new_session=True,\n"
    ")\n"
    "branch_out.write_text(\n"
    "    json.dumps({'pid': os.getpid(), 'ppid': os.getppid(), 'leaf_pid': leaf.pid}),\n"
    "    encoding='utf-8',\n"
    ")\n"
    "time.sleep(hold)\n"
)


def ignore_cancel(params: dict[str, Any], ctx: TaskContext) -> None:
    """Appel bloquant qui ignore l'annulation et peut créer des descendants détachés."""
    child_pid: int | None = None
    branches: list[int] = []
    detach_child = params.get("detach_child", False)
    if type(detach_child) is not bool:
        raise ValueError("detach_child doit être un booléen")
    spawn_descendant_tree = params.get("spawn_descendant_tree", False)
    if type(spawn_descendant_tree) is not bool:
        raise ValueError("spawn_descendant_tree doit être un booléen")
    if detach_child and not params.get("spawn_child"):
        raise ValueError("detach_child exige spawn_child=true")
    if spawn_descendant_tree and not (params.get("spawn_child") and detach_child):
        raise ValueError("spawn_descendant_tree exige spawn_child=true et detach_child=true")
    if detach_child and os.name != "posix":
        raise RuntimeError("detach_child exige une plateforme POSIX")
    pid_file = params.get("pid_file")
    if spawn_descendant_tree:
        if not pid_file:
            raise ValueError("spawn_descendant_tree exige pid_file")
        pid_path = Path(pid_file)
        pid_path.parent.mkdir(parents=True, exist_ok=True)
        hold = str(float(params.get("seconds", 600)))
        for index in range(2):
            branch = subprocess.Popen(  # noqa: S603 (commande fixe de la sonde)
                [
                    sys.executable,
                    "-c",
                    _DESCENDANT_TREE_BRANCH_CODE,
                    str(pid_path.parent / f"detached-branch-{index}.json"),
                    str(pid_path.parent / f"detached-leaf-{index}.json"),
                    hold,
                    _DESCENDANT_TREE_LEAF_CODE,
                ],
                start_new_session=True,
            )
            branches.append(branch.pid)
    elif params.get("spawn_child"):
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(600)"],
            start_new_session=detach_child,
        )
        child_pid = child.pid
    if pid_file:
        record: dict[str, Any] = {"worker": os.getpid(), "child": child_pid}
        if spawn_descendant_tree:
            record["branches"] = branches
        Path(pid_file).write_text(json.dumps(record), encoding="utf-8")
    time.sleep(float(params.get("seconds", 60)))


def silent(params: dict[str, Any], ctx: TaskContext) -> None:
    """Simule un zombie : à la 1re tentative, plus de battement de cœur pendant ``seconds``.

    Les DEUX tentatives écrivent un résultat portant leur numéro : le résultat final doit
    toujours être celui de la tentative gagnante.
    """
    if ctx.attempt == 1:
        ctx.pause_heartbeat(True)
        time.sleep(float(params.get("seconds", 3)))
        ctx.pause_heartbeat(False)
    else:
        time.sleep(float(params.get("retry_seconds", 0.2)))
    ctx.note({"attempt": ctx.attempt})


def mem_hog(params: dict[str, Any], ctx: TaskContext) -> None:
    """Croissance mémoire progressive : le garde-fou a le temps de réagir."""
    chunk = int(params.get("chunk_mb", 32)) * MB
    delay = float(params.get("delay_ms", 20)) / 1000
    max_total = int(params.get("max_mb", 2000)) * MB
    held: list[bytearray] = []
    total = 0
    while total < max_total:
        held.append(_touch(bytearray(chunk)))
        total += chunk
        ctx.progress(min(total / max_total, 1.0))
        time.sleep(delay)
    ctx.note({"allocated_mb": total // MB, "stopped": False})


def mem_spike(params: dict[str, Any], ctx: TaskContext) -> None:
    """Allocation brutale en un seul appel : le garde-fou ne peut pas l'empêcher."""
    size_mb = int(params.get("mb", 1000))
    held = _touch(bytearray(size_mb * MB))
    ctx.note({"allocated_mb": len(held) // MB, "stopped": False})
    time.sleep(float(params.get("hold_s", 1.0)))


_CHILD_CODE = (
    "import pathlib, sys, time\n"
    "mb, out, hold = int(sys.argv[1]), pathlib.Path(sys.argv[2]), float(sys.argv[3])\n"
    "try:\n"
    "    buf = bytearray(mb * 1024 * 1024)\n"
    "    for i in range(0, len(buf), 4096):\n"
    "        buf[i] = 1\n"
    "    out.write_text('ok')\n"
    "    time.sleep(hold)\n"
    "except MemoryError:\n"
    "    out.write_text('memory_error')\n"
)


def tree_alloc(params: dict[str, Any], ctx: TaskContext) -> None:
    """Le worker lance N processus fils qui allouent chacun ``child_mb`` : somme > limite.

    Sert à montrer ce que borne réellement chaque mécanisme : une limite PAR PROCESSUS laisse
    passer l'arbre entier ; une limite AGRÉGÉE (ou le garde-fou RSS) le borne.
    """
    children = int(params["children"])
    child_mb = int(params["child_mb"])
    hold = float(params.get("hold_s", 1.5))
    stagger = float(params.get("stagger_s", 0.5))
    scratch = ctx.result_path.parent
    started: list[tuple[Path, subprocess.Popen[bytes]]] = []
    for i in range(children):
        out = scratch / f"child-{i}.txt"
        proc = subprocess.Popen(  # noqa: S603  (commande fixe, sans entrée utilisateur)
            [sys.executable, "-c", _CHILD_CODE, str(child_mb), str(out), str(hold)]
        )
        started.append((out, proc))
        time.sleep(stagger)
    outcomes: list[str] = []
    for out, proc in started:
        proc.wait()
        outcomes.append(out.read_text() if out.exists() else f"exit_{proc.returncode}")
    ctx.note({"children": children, "child_mb": child_mb, "outcomes": outcomes})


def probe_alloc(params: dict[str, Any], ctx: TaskContext) -> None:
    """Tente une allocation avec une bibliothèque donnée et consigne l'issue (limites de l'OS)."""
    lib = str(params["lib"])
    size_mb = int(params["mb"])
    result: dict[str, Any] = {"lib": lib, "mb": size_mb}
    try:
        if lib == "python":
            _touch(bytearray(size_mb * MB))
        elif lib == "numpy":
            np = importlib.import_module("numpy")
            arr = np.ones(size_mb * MB // 8)
            result["checksum"] = float(arr[::512].sum())
        elif lib == "duckdb":
            duckdb = importlib.import_module("duckdb")
            con = duckdb.connect(":memory:")
            rows = max(size_mb * MB // 16, 1)
            con.execute("CREATE TABLE t AS SELECT range AS i, random() AS r FROM range(?)", [rows])
            result["rows"] = con.execute("SELECT count(*) FROM t").fetchone()[0]
        else:
            result["outcome"] = "unknown_lib"
            ctx.note(result)
            return
        result["outcome"] = "ok"
    except MemoryError:
        result["outcome"] = "memory_error"
    except ImportError as exc:
        result["outcome"] = "import_failed"
        result["detail"] = str(exc)[:200]
    except Exception as exc:
        result["outcome"] = "error"
        result["detail"] = f"{type(exc).__name__}: {exc}"[:200]
    ctx.note(result)


def duckdb_bounded(params: dict[str, Any], ctx: TaskContext) -> None:
    """Tri plus gros que le budget mémoire de DuckDB : il doit déborder sur disque, pas en RAM."""
    duckdb = importlib.import_module("duckdb")
    rows = int(params["rows"])
    limit_mb = int(params["memory_limit_mb"])
    temp_dir = str(params["temp_dir"]).replace("'", "''")
    con = duckdb.connect(":memory:")
    con.execute(f"SET memory_limit='{limit_mb}MB'")
    con.execute(f"SET temp_directory='{temp_dir}'")
    row = con.execute(
        "SELECT sum(i) FROM (SELECT i FROM (SELECT range AS i, random() AS r FROM range(?))"
        " ORDER BY r)",
        [rows],
    ).fetchone()
    ctx.note(
        {
            "rows": rows,
            "memory_limit_mb": limit_mb,
            "correct": row is not None and int(row[0]) == rows * (rows - 1) // 2,
        }
    )


def import_probe(params: dict[str, Any], ctx: TaskContext) -> None:
    """Mesure le coût d'import de bibliothèques (démarrage d'un worker)."""
    timings: dict[str, float | None] = {}
    for name in params.get("modules", []):
        started = time.perf_counter()
        try:
            importlib.import_module(name)
            timings[name] = round((time.perf_counter() - started) * 1000, 1)
        except ImportError:
            timings[name] = None
    ctx.note({"import_ms": timings})


# Une tâche n'est reprenable qu'après audit explicite de son idempotence et de ses effets.
# Toutes les tâches du spike restent non reprenables par défaut.
TASK_RESUMABILITY: dict[str, bool] = {
    "noop": False,
    "blocks": False,
    "ignore_cancel": False,
    "silent": False,
    "mem_hog": False,
    "mem_spike": False,
    "tree_alloc": False,
    "probe_alloc": False,
    "duckdb_bounded": False,
    "import_probe": False,
}


def is_task_resumable(kind: str) -> bool:
    """Indique si une tâche a été explicitement déclarée sûre à reprendre."""
    return TASK_RESUMABILITY.get(kind, False)


TASKS: dict[str, Callable[[dict[str, Any], TaskContext], None]] = {
    "noop": noop,
    "blocks": blocks,
    "ignore_cancel": ignore_cancel,
    "silent": silent,
    "mem_hog": mem_hog,
    "mem_spike": mem_spike,
    "tree_alloc": tree_alloc,
    "probe_alloc": probe_alloc,
    "duckdb_bounded": duckdb_bounded,
    "import_probe": import_probe,
}
