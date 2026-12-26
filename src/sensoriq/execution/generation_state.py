"""Durable, private state for the locally managed Supervisor generation."""

from __future__ import annotations

import os
import re
import sqlite3
import stat
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from platformdirs import user_state_path

GenerationPhase = Literal["starting", "running", "stopping", "stopped"]
_GENERATION_RE = re.compile(r"[0-9a-f]{32}")


class GenerationStateError(RuntimeError):
    """A persisted Supervisor generation cannot be read or safely changed."""


@dataclass(frozen=True, slots=True)
class GenerationRecord:
    """Persisted data needed to reconnect to one Supervisor generation."""

    generation_id: str
    phase: GenerationPhase
    runtime_dir: str
    database_path: str
    workdir: str
    main_pid: int | None
    control_group: str | None
    updated_at: str


def default_generation_state_path() -> Path:
    """Return the per-user durable state database path."""
    return (
        Path(user_state_path(appname="SensorIQ", appauthor=False))
        / "execution"
        / "supervisor.sqlite3"
    )


def _validate_generation_id(value: str) -> None:
    if not isinstance(value, str) or _GENERATION_RE.fullmatch(value) is None:
        raise GenerationStateError("identifiant de génération invalide")


def _validate_control_group(value: str | None) -> None:
    if value is None:
        return
    if (
        not isinstance(value, str)
        or not value.startswith("/")
        or value == "/"
        or len(value) > 4096
        or any(part in {"", ".", ".."} for part in value.split("/")[1:])
    ):
        raise GenerationStateError("ControlGroup persistant invalide")


class GenerationStateStore:
    """Small SQLite state store; SQLite serializes concurrent CLI transitions."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or default_generation_state_path()).expanduser().absolute()
        self._prepare_storage()
        try:
            with closing(self._connect()) as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS supervisor_generation (
                        singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                        generation_id TEXT NOT NULL CHECK (length(generation_id) = 32),
                        phase TEXT NOT NULL CHECK (
                            phase IN ('starting', 'running', 'stopping', 'stopped')
                        ),
                        runtime_dir TEXT NOT NULL,
                        database_path TEXT NOT NULL,
                        workdir TEXT NOT NULL,
                        main_pid INTEGER CHECK (main_pid IS NULL OR main_pid > 1),
                        control_group TEXT,
                        updated_at TEXT NOT NULL
                    )
                    """
                )
                columns = {
                    row["name"]
                    for row in connection.execute("PRAGMA table_info(supervisor_generation)")
                }
                expected = {
                    "singleton",
                    "generation_id",
                    "phase",
                    "runtime_dir",
                    "database_path",
                    "workdir",
                    "main_pid",
                    "control_group",
                    "updated_at",
                }
                if columns != expected:
                    raise GenerationStateError(
                        "schéma de l'état Supervisor absent ou non pris en charge"
                    )
            self._restrict_file_permissions()
        except sqlite3.Error as error:
            raise GenerationStateError("initialisation de l'état Supervisor impossible") from error

    def _prepare_storage(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory = self.path.parent.lstat()
            if stat.S_ISLNK(directory.st_mode) or not stat.S_ISDIR(directory.st_mode):
                raise GenerationStateError(
                    "le dossier d'état Supervisor n'est pas un répertoire sûr"
                )
            if os.name == "posix":
                get_effective_uid = getattr(os, "geteuid", None)
                if get_effective_uid is None or directory.st_uid != get_effective_uid():
                    raise GenerationStateError(
                        "le dossier d'état Supervisor a un propriétaire inattendu"
                    )
                if stat.S_IMODE(directory.st_mode) & 0o077:
                    self.path.parent.chmod(0o700)

            try:
                database = self.path.lstat()
            except FileNotFoundError:
                return
            if stat.S_ISLNK(database.st_mode) or not stat.S_ISREG(database.st_mode):
                raise GenerationStateError(
                    "le fichier d'état Supervisor n'est pas un fichier régulier"
                )
            if os.name == "posix":
                get_effective_uid = getattr(os, "geteuid", None)
                if get_effective_uid is None or database.st_uid != get_effective_uid():
                    raise GenerationStateError(
                        "le fichier d'état Supervisor a un propriétaire inattendu"
                    )
                if stat.S_IMODE(database.st_mode) & 0o077:
                    self.path.chmod(0o600)
        except OSError as error:
            raise GenerationStateError("préparation du stockage Supervisor impossible") from error

    def _restrict_file_permissions(self) -> None:
        if os.name == "posix":
            try:
                self.path.chmod(0o600)
            except OSError as error:
                raise GenerationStateError(
                    "impossible de restreindre les permissions de l'état Supervisor"
                ) from error

    def _connect(self) -> sqlite3.Connection:
        try:
            connection = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA busy_timeout=5000")
            connection.execute("PRAGMA synchronous=FULL")
            self._restrict_file_permissions()
            return connection
        except sqlite3.Error as error:
            raise GenerationStateError("ouverture de l'état Supervisor impossible") from error

    @staticmethod
    def _record(row: sqlite3.Row | None) -> GenerationRecord | None:
        if row is None:
            return None
        generation_id = str(row["generation_id"])
        _validate_generation_id(generation_id)
        phase = str(row["phase"])
        if phase not in {"starting", "running", "stopping", "stopped"}:
            raise GenerationStateError("phase persistée du Supervisor invalide")
        control_group = row["control_group"]
        _validate_control_group(control_group)
        main_pid = row["main_pid"]
        if main_pid is not None and (type(main_pid) is not int or main_pid <= 1):
            raise GenerationStateError("MainPID persisté invalide")
        if (main_pid is None) != (control_group is None):
            raise GenerationStateError("identité persistée du Supervisor incomplète")
        if phase == "starting" and main_pid is not None:
            raise GenerationStateError(
                "une génération starting ne doit pas avoir d'identité active"
            )
        if phase == "running" and main_pid is None:
            raise GenerationStateError(
                "identité persistée manquante : une génération running doit "
                "avoir une identité active"
            )
        return GenerationRecord(
            generation_id=generation_id,
            phase=phase,  # type: ignore[arg-type]
            runtime_dir=str(row["runtime_dir"]),
            database_path=str(row["database_path"]),
            workdir=str(row["workdir"]),
            main_pid=main_pid,
            control_group=control_group,
            updated_at=str(row["updated_at"]),
        )

    def get(self) -> GenerationRecord | None:
        try:
            with closing(self._connect()) as connection:
                row = connection.execute(
                    "SELECT * FROM supervisor_generation WHERE singleton = 1"
                ).fetchone()
            return self._record(row)
        except sqlite3.Error as error:
            raise GenerationStateError("lecture de l'état Supervisor impossible") from error

    def reserve_start(
        self,
        generation_id: str,
        *,
        runtime_dir: str | Path,
        database_path: str | Path,
        workdir: str | Path,
    ) -> GenerationRecord:
        """Atomically reserve the singleton slot before invoking systemd-run."""
        _validate_generation_id(generation_id)
        values = (
            str(Path(runtime_dir).expanduser().absolute()),
            str(Path(database_path).expanduser().absolute()),
            str(Path(workdir).expanduser().absolute()),
        )
        now = datetime.now(UTC).isoformat()
        try:
            with closing(self._connect()) as connection:
                connection.execute("BEGIN IMMEDIATE")
                current = self._record(
                    connection.execute(
                        "SELECT * FROM supervisor_generation WHERE singleton = 1"
                    ).fetchone()
                )
                if current is not None and current.phase != "stopped":
                    raise GenerationStateError(
                        f"une génération existe déjà (phase={current.phase}, "
                        f"generation_id={current.generation_id})"
                    )
                connection.execute(
                    """
                    INSERT INTO supervisor_generation (
                        singleton, generation_id, phase, runtime_dir,
                        database_path, workdir, main_pid, control_group, updated_at
                    ) VALUES (1, ?, 'starting', ?, ?, ?, NULL, NULL, ?)
                    ON CONFLICT(singleton) DO UPDATE SET
                        generation_id=excluded.generation_id,
                        phase='starting',
                        runtime_dir=excluded.runtime_dir,
                        database_path=excluded.database_path,
                        workdir=excluded.workdir,
                        main_pid=NULL,
                        control_group=NULL,
                        updated_at=excluded.updated_at
                    """,
                    (generation_id, *values, now),
                )
                connection.execute("COMMIT")
            record = self.get()
            if record is None:
                raise GenerationStateError("réservation Supervisor non persistée")
            return record
        except sqlite3.Error as error:
            raise GenerationStateError("réservation de génération impossible") from error

    def _transition(
        self,
        generation_id: str,
        *,
        phase: GenerationPhase,
        main_pid: int | None = None,
        control_group: str | None = None,
        update_identity: bool = False,
    ) -> GenerationRecord:
        _validate_generation_id(generation_id)
        _validate_control_group(control_group)
        if main_pid is not None and (type(main_pid) is not int or main_pid <= 1):
            raise GenerationStateError("MainPID invalide")
        allowed_previous_phases: dict[GenerationPhase, set[GenerationPhase]] = {
            "running": {"starting", "running"},
            "stopping": {"starting", "running", "stopping"},
            "stopped": {"starting", "running", "stopping", "stopped"},
        }
        allowed_previous = allowed_previous_phases.get(phase)
        if allowed_previous is None:
            raise GenerationStateError("transition de phase Supervisor non prise en charge")

        now = datetime.now(UTC).isoformat()
        try:
            with closing(self._connect()) as connection:
                connection.execute("BEGIN IMMEDIATE")
                current = self._record(
                    connection.execute(
                        "SELECT * FROM supervisor_generation WHERE singleton = 1"
                    ).fetchone()
                )
                if current is None or current.generation_id != generation_id:
                    raise GenerationStateError("la génération persistée a changé")
                if current.phase not in allowed_previous:
                    raise GenerationStateError(
                        f"transition interdite : {current.phase} vers {phase}"
                    )
                if update_identity:
                    cursor = connection.execute(
                        """
                        UPDATE supervisor_generation
                        SET phase = ?, updated_at = ?, main_pid = ?, control_group = ?
                        WHERE singleton = 1 AND generation_id = ?
                        """,
                        (phase, now, main_pid, control_group, generation_id),
                    )
                else:
                    cursor = connection.execute(
                        """
                        UPDATE supervisor_generation
                        SET phase = ?, updated_at = ?
                        WHERE singleton = 1 AND generation_id = ?
                        """,
                        (phase, now, generation_id),
                    )
                if cursor.rowcount != 1:
                    raise GenerationStateError("la génération persistée a changé")
                connection.execute("COMMIT")
            record = self.get()
            if record is None:
                raise GenerationStateError("état Supervisor disparu après transition")
            return record
        except sqlite3.Error as error:
            raise GenerationStateError("transition d'état Supervisor impossible") from error

    def mark_running(
        self,
        generation_id: str,
        *,
        main_pid: int,
        control_group: str,
    ) -> GenerationRecord:
        return self._transition(
            generation_id,
            phase="running",
            main_pid=main_pid,
            control_group=control_group,
            update_identity=True,
        )

    def mark_stopping(self, generation_id: str) -> GenerationRecord:
        return self._transition(generation_id, phase="stopping")

    def mark_stopped(self, generation_id: str) -> GenerationRecord:
        return self._transition(generation_id, phase="stopped")
