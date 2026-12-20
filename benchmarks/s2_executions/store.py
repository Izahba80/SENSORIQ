"""File d'exécutions minimale sur SQLite pour le spike S2 (ADR-007).

Reproduit les colonnes utiles de la table ``execution`` (architecture v2.0, §7) : la file et
la provenance partagent la même table. Les horodatages sont des secondes epoch (flottants)
pour simplifier le spike ; la production utilisera des TIMESTAMP UTC.

Toute écriture venant d'un worker est **gardée** par (identifiant, worker, tentative, état) :
un worker déclaré orphelin puis revenu à la vie (« zombie ») ne peut pas écraser le résultat
d'une tentative plus récente.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS execution (
    id               TEXT PRIMARY KEY,
    kind             TEXT NOT NULL,
    state            TEXT NOT NULL,
    priority         INTEGER NOT NULL DEFAULT 0,
    params           TEXT NOT NULL,
    progress         REAL,
    worker_id        TEXT,
    claim_count      INTEGER NOT NULL DEFAULT 0,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    heartbeat_at     REAL,
    created_at       REAL NOT NULL,
    started_at       REAL,
    finished_at      REAL,
    error            TEXT,
    result_sha256    TEXT,
    estimated_bytes  INTEGER NOT NULL DEFAULT 0 CHECK (estimated_bytes >= 0),
    heavy            INTEGER NOT NULL DEFAULT 0 CHECK (heavy IN (0, 1))
);
CREATE INDEX IF NOT EXISTS ix_execution_queue ON execution (state, priority DESC, created_at);
CREATE TABLE IF NOT EXISTS run_log (
    execution_id TEXT NOT NULL,
    attempt      INTEGER NOT NULL,
    worker_id    TEXT NOT NULL,
    ran_at       REAL NOT NULL,
    PRIMARY KEY (execution_id, attempt)
);
"""

VALID_SYNCHRONOUS = frozenset({"OFF", "NORMAL", "FULL"})
TERMINAL_STATES = frozenset({"succeeded", "failed", "cancelled"})


@dataclass(frozen=True)
class Claim:
    """Une exécution prise en charge par un worker."""

    id: str
    kind: str
    params: dict[str, Any]
    attempt: int
    estimated_bytes: int
    heavy: bool


def connect(
    path: Path | str, *, synchronous: str = "NORMAL", busy_timeout_ms: int = 5000
) -> sqlite3.Connection:
    """Ouvre une connexion configurée comme le ferait la production (WAL, clés étrangères)."""
    mode = synchronous.upper()
    if mode not in VALID_SYNCHRONOUS:
        msg = f"synchronous invalide : {synchronous}"
        raise ValueError(msg)
    conn = sqlite3.connect(str(path), timeout=busy_timeout_ms / 1000, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA synchronous={mode}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
    return conn


def init_db(path: Path | str, *, synchronous: str = "NORMAL") -> None:
    """Crée le schéma si nécessaire."""
    conn = connect(path, synchronous=synchronous)
    try:
        conn.executescript(SCHEMA)
        # Migration additive pour les bases S2 créées avant l'admission mémoire.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(execution)")}
        if "estimated_bytes" not in columns:
            conn.execute(
                "ALTER TABLE execution ADD COLUMN estimated_bytes "
                "INTEGER NOT NULL DEFAULT 0 CHECK (estimated_bytes >= 0)"
            )
        if "heavy" not in columns:
            conn.execute(
                "ALTER TABLE execution ADD COLUMN heavy "
                "INTEGER NOT NULL DEFAULT 0 CHECK (heavy IN (0, 1))"
            )
    finally:
        conn.close()


def enqueue(
    conn: sqlite3.Connection,
    kind: str,
    params: dict[str, Any] | None = None,
    *,
    priority: int = 0,
    now: float | None = None,
    estimated_bytes: int = 0,
    heavy: bool = False,
) -> str:
    """Ajoute une exécution à l'état ``queued`` et renvoie son identifiant."""
    if type(estimated_bytes) is not int or estimated_bytes < 0:
        raise ValueError("estimated_bytes doit être un entier positif ou nul")
    if type(heavy) is not bool:
        raise ValueError("heavy doit être un booléen")
    exec_id = uuid.uuid4().hex
    conn.execute(
        "INSERT INTO execution "
        "(id, kind, state, priority, params, created_at, estimated_bytes, heavy)"
        " VALUES (?, ?, 'queued', ?, ?, ?, ?, ?)",
        (
            exec_id,
            kind,
            priority,
            json.dumps(params or {}),
            time.time() if now is None else now,
            estimated_bytes,
            int(heavy),
        ),
    )
    return exec_id


def claim(conn: sqlite3.Connection, worker_id: str, *, now: float | None = None) -> Claim | None:
    """Prend atomiquement la prochaine exécution (priorité décroissante, puis ancienneté).

    ``BEGIN IMMEDIATE`` prend le verrou d'écriture d'emblée : deux workers ne peuvent pas
    lire la même ligne ``queued`` avant que l'un d'eux l'ait passée à ``running``.
    """
    stamp = time.time() if now is None else now
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "UPDATE execution SET state='running', worker_id=?, started_at=?, heartbeat_at=?,"
            " claim_count=claim_count+1, progress=0"
            " WHERE id = (SELECT id FROM execution WHERE state='queued'"
            "             ORDER BY priority DESC, created_at LIMIT 1)"
            " RETURNING id, kind, params, claim_count, estimated_bytes, heavy",
            (worker_id, stamp, stamp),
        ).fetchone()
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    if row is None:
        return None
    return Claim(
        id=row["id"],
        kind=row["kind"],
        params=json.loads(row["params"]),
        attempt=row["claim_count"],
        estimated_bytes=row["estimated_bytes"],
        heavy=bool(row["heavy"]),
    )


def heartbeat(
    conn: sqlite3.Connection,
    exec_id: str,
    worker_id: str,
    attempt: int,
    *,
    now: float | None = None,
) -> bool:
    """Renouvelle le battement de cœur ; ``False`` si le worker n'est plus propriétaire."""
    cur = conn.execute(
        "UPDATE execution SET heartbeat_at=? WHERE id=? AND worker_id=? AND claim_count=?"
        " AND state='running'",
        (time.time() if now is None else now, exec_id, worker_id, attempt),
    )
    return cur.rowcount == 1


def set_progress(
    conn: sqlite3.Connection, exec_id: str, worker_id: str, attempt: int, value: float
) -> bool:
    """Enregistre la progression (garde de propriété identique au battement de cœur)."""
    cur = conn.execute(
        "UPDATE execution SET progress=? WHERE id=? AND worker_id=? AND claim_count=?"
        " AND state='running'",
        (value, exec_id, worker_id, attempt),
    )
    return cur.rowcount == 1


def is_cancel_requested(conn: sqlite3.Connection, exec_id: str) -> bool:
    row = conn.execute("SELECT cancel_requested FROM execution WHERE id=?", (exec_id,)).fetchone()
    return bool(row and row["cancel_requested"])


def request_cancel(conn: sqlite3.Connection, exec_id: str, *, now: float | None = None) -> str:
    """Demande l'annulation. Une exécution encore en file est annulée immédiatement."""
    stamp = time.time() if now is None else now
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT state FROM execution WHERE id=?", (exec_id,)).fetchone()
        if row is None:
            state = "unknown"
        elif row["state"] == "queued":
            conn.execute(
                "UPDATE execution SET state='cancelled', cancel_requested=1, finished_at=?"
                " WHERE id=?",
                (stamp, exec_id),
            )
            state = "cancelled"
        elif row["state"] == "running":
            conn.execute("UPDATE execution SET cancel_requested=1 WHERE id=?", (exec_id,))
            state = "running"
        else:
            state = str(row["state"])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return state


def finish(
    conn: sqlite3.Connection,
    exec_id: str,
    worker_id: str,
    attempt: int,
    state: str,
    error: dict[str, Any] | None = None,
    *,
    result_sha256: str | None = None,
    now: float | None = None,
) -> bool:
    """Termine une exécution avec un état terminal et un résultat cohérent.

    ``False`` si le worker a perdu la propriété. Un résultat ne peut être associé qu'à
    ``succeeded`` ; les annulations et échecs ne publient jamais de pointeur.
    """
    if state not in TERMINAL_STATES:
        raise ValueError(f"état terminal invalide : {state}")
    if result_sha256 is not None and state != "succeeded":
        raise ValueError("result_sha256 est réservé à l'état succeeded")
    cur = conn.execute(
        "UPDATE execution SET state=CASE"
        " WHEN cancel_requested=1 AND ?='succeeded' THEN 'cancelled' ELSE ? END,"
        " finished_at=?, error=?, result_sha256=CASE"
        " WHEN cancel_requested=1 AND ?='succeeded' THEN NULL ELSE ? END"
        " WHERE id=? AND worker_id=? AND claim_count=? AND state='running'",
        (
            state,
            state,
            time.time() if now is None else now,
            json.dumps(error) if error else None,
            state,
            result_sha256,
            exec_id,
            worker_id,
            attempt,
        ),
    )
    return cur.rowcount == 1


def still_owner(conn: sqlite3.Connection, exec_id: str, worker_id: str, attempt: int) -> bool:
    """Contrôle de propriété AVANT publication (le garde de ``finish`` reste l'arbitre final)."""
    row = conn.execute(
        "SELECT 1 FROM execution WHERE id=? AND worker_id=? AND claim_count=? AND state='running'",
        (exec_id, worker_id, attempt),
    ).fetchone()
    return row is not None


def force_finish_for_worker(
    conn: sqlite3.Connection,
    worker_id: str,
    state: str,
    error: dict[str, Any],
    *,
    now: float | None = None,
) -> list[str]:
    """Finalise les exécutions d'un worker dont l'arrêt a été vérifié par le superviseur.

    Cette fonction ne prouve pas elle-même la mort du worker : son appelant doit l'avoir
    établie. Un résultat antérieur est systématiquement invalidé lors d'une finalisation forcée.
    """
    if state not in TERMINAL_STATES:
        raise ValueError(f"état terminal invalide : {state}")
    rows = conn.execute(
        "UPDATE execution SET state=?, finished_at=?, error=?, result_sha256=NULL WHERE worker_id=?"
        " AND state='running' RETURNING id",
        (state, time.time() if now is None else now, json.dumps(error), worker_id),
    ).fetchall()
    return [r["id"] for r in rows]


def sweep_orphans(
    conn: sqlite3.Connection, *, stale_before: float, now: float, requeue: bool
) -> list[str]:
    """Traite les exécutions ``running`` dont le battement de cœur est plus ancien que le seuil.

    Avec ``requeue``, l'exécution repart en file (modules reprenables) ; sinon elle échoue
    avec le code ``orphaned``.
    """
    error = json.dumps({"code": "orphaned", "requeued": requeue})
    if requeue:
        rows = conn.execute(
            "UPDATE execution SET state='queued', worker_id=NULL, heartbeat_at=NULL,"
            " started_at=NULL, result_sha256=NULL, error=? WHERE state='running'"
            " AND heartbeat_at < ? RETURNING id",
            (error, stale_before),
        ).fetchall()
    else:
        rows = conn.execute(
            "UPDATE execution SET state='failed', finished_at=?, error=? WHERE state='running'"
            " AND heartbeat_at < ? RETURNING id",
            (now, error, stale_before),
        ).fetchall()
    return [r["id"] for r in rows]


def record_run(conn: sqlite3.Connection, exec_id: str, attempt: int, worker_id: str) -> bool:
    """Journalise le début d'une tentative ; ``False`` si cette tentative a déjà été exécutée."""
    try:
        conn.execute(
            "INSERT INTO run_log (execution_id, attempt, worker_id, ran_at) VALUES (?, ?, ?, ?)",
            (exec_id, attempt, worker_id, time.time()),
        )
    except sqlite3.IntegrityError:
        return False
    return True


def get(conn: sqlite3.Connection, exec_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM execution WHERE id=?", (exec_id,)).fetchone()
    if row is None:
        raise KeyError(exec_id)
    return row  # type: ignore[no-any-return]


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT state, count(*) AS n FROM execution GROUP BY state").fetchall()
    return {r["state"]: r["n"] for r in rows}
