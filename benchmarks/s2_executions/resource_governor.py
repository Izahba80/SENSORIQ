"""Gouverneur mémoire expérimental du spike S2.

Les réservations représentent les estimations déclarées par les modules, pas le RSS réel.
"""

from __future__ import annotations

import math
import re
import sqlite3
import sys
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Self

CancellationCheck = Callable[[], bool]
_SQLITE_INTEGER_MAX = (1 << 63) - 1


def _mask_sql_comments(sql: str) -> str:
    """Remplace les commentaires SQL par des espaces sans décaler les positions."""
    characters = list(sql)
    position = 0
    quote: str | None = None

    while position < len(sql):
        char = sql[position]
        if quote is not None:
            if char == quote:
                if quote != "]" and position + 1 < len(sql) and sql[position + 1] == quote:
                    position += 2
                    continue
                quote = None
            position += 1
            continue

        if char in {"'", '"', chr(96)}:
            quote = char
            position += 1
            continue
        if char == "[":
            quote = "]"
            position += 1
            continue
        if sql.startswith("--", position):
            end = position
            while end < len(sql) and sql[end] not in "\r\n":
                end += 1
        elif sql.startswith("/*", position):
            comment_end = sql.find("*/", position + 2)
            end = len(sql) if comment_end == -1 else comment_end + 2
        else:
            position += 1
            continue

        for index in range(position, end):
            if characters[index] not in "\r\n":
                characters[index] = " "
        position = end

    return "".join(characters)


def _mask_sql_quoted_regions(sql: str) -> str:
    """Masque les chaînes et identifiants cités sans modifier les positions."""
    characters = list(sql)
    position = 0
    while position < len(sql):
        opening = sql[position]
        if opening not in {"'", '"', chr(96), "["}:
            position += 1
            continue
        closing = "]" if opening == "[" else opening
        start = position
        position += 1
        while position < len(sql):
            if sql[position] == closing:
                if opening != "[" and position + 1 < len(sql) and sql[position + 1] == closing:
                    position += 2
                    continue
                position += 1
                break
            position += 1
        for index in range(start, position):
            if characters[index] not in "\r\n":
                characters[index] = " "
    return "".join(characters)


def _read_sql_identifier(sql: str, position: int) -> tuple[str, int, bool] | None:
    """Lit un identifiant SQL simple ou cité à une position donnée."""
    if position >= len(sql):
        return None

    opening = sql[position]
    if opening in {"'", '"', chr(96), "["}:
        closing = "]" if opening == "[" else opening
        value: list[str] = []
        position += 1
        while position < len(sql):
            char = sql[position]
            if char == closing:
                if opening != "[" and position + 1 < len(sql) and sql[position + 1] == closing:
                    value.append(closing)
                    position += 2
                    continue
                return "".join(value), position + 1, True
            value.append(char)
            position += 1
        return None

    match = re.match(r"[^\W\d]\w*", sql[position:], flags=re.UNICODE)
    if match is None:
        return None
    return match.group(0), position + len(match.group(0)), False


def _has_nondefault_collation(sql: str) -> bool:
    """Détecte les clauses COLLATE sans confondre mots-clés et identifiants cités."""
    position = 0
    while position < len(sql):
        if sql[position].isspace():
            position += 1
            continue

        if sql[position] == "'":
            position += 1
            while position < len(sql):
                if sql[position] == "'":
                    if position + 1 < len(sql) and sql[position + 1] == "'":
                        position += 2
                        continue
                    position += 1
                    break
                position += 1
            continue

        identifier = _read_sql_identifier(sql, position)
        if identifier is None:
            position += 1
            continue

        value, end, quoted = identifier
        if not quoted and value.upper() == "COLLATE":
            next_position = end
            while next_position < len(sql) and sql[next_position].isspace():
                next_position += 1
            collation = _read_sql_identifier(sql, next_position)
            if collation is not None and collation[0].upper() != "BINARY":
                return True
            if collation is not None:
                position = collation[1]
                continue
        position = end

    return False


class AdmissionCancelledError(Exception):
    """L'admission a été interrompue à la demande du worker."""


def _validate_request(estimated_bytes: int, heavy: bool, timeout: float | None) -> None:
    if (
        type(estimated_bytes) is not int
        or estimated_bytes < 0
        or estimated_bytes > _SQLITE_INTEGER_MAX
    ):
        raise ValueError(
            "estimated_bytes doit être un entier positif ou nul représentable par SQLite"
        )
    if type(heavy) is not bool:
        raise ValueError("heavy doit être un booléen")
    if timeout is not None and (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout < 0
    ):
        raise ValueError("timeout doit être un nombre fini positif ou nul")


def _check_cancelled(cancelled: CancellationCheck | None) -> None:
    if cancelled is not None and cancelled():
        raise AdmissionCancelledError("admission.cancelled")


class ResourceLease:
    """Réservation mémoire et, si nécessaire, un créneau d'exécution lourde."""

    def __init__(self, governor: ResourceGovernor, estimated_bytes: int, heavy: bool) -> None:
        self._governor = governor
        self._estimated_bytes = estimated_bytes
        self._heavy = heavy
        self._released = False

    @property
    def estimated_bytes(self) -> int:
        return self._estimated_bytes

    @property
    def heavy(self) -> bool:
        return self._heavy

    def release(self) -> None:
        self._governor._release(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if exc is None:
            self.release()
            return
        try:
            self.release()
        except BaseException as release_error:
            if isinstance(exc, BaseException):
                exc.add_note(f"Échec de la libération de la réservation : {release_error!r}")


class ResourceGovernor:
    """Admission atomique selon le budget mémoire et le nombre de tâches lourdes."""

    def __init__(
        self,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
        poll_interval: float = 0.02,
    ) -> None:
        if (
            type(available_memory_bytes) is not int
            or available_memory_bytes <= 0
            or available_memory_bytes > _SQLITE_INTEGER_MAX
        ):
            raise ValueError(
                "available_memory_bytes doit être un entier positif représentable par SQLite"
            )
        if (
            isinstance(budget_fraction, bool)
            or not isinstance(budget_fraction, (int, float))
            or not math.isfinite(budget_fraction)
            or not 0 < budget_fraction <= 1
        ):
            raise ValueError("budget_fraction doit être dans ]0, 1]")
        if type(max_heavy) is not int or not 0 <= max_heavy <= _SQLITE_INTEGER_MAX:
            raise ValueError(
                "max_heavy doit être un entier positif ou nul représentable par SQLite"
            )
        if (
            isinstance(poll_interval, bool)
            or not isinstance(poll_interval, (int, float))
            or not math.isfinite(poll_interval)
            or poll_interval <= 0
        ):
            raise ValueError("poll_interval doit être strictement positif")

        self.available_memory_bytes = available_memory_bytes
        if budget_fraction == 1:
            self.budget_bytes = available_memory_bytes
        else:
            self.budget_bytes = int(available_memory_bytes * budget_fraction)
        self.max_heavy = max_heavy
        self.poll_interval = float(poll_interval)
        self._reserved_bytes = 0
        self._active_heavy = 0
        self._condition = threading.Condition()

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        cancelled: CancellationCheck | None = None,
    ) -> ResourceLease:
        _validate_request(estimated_bytes, heavy, timeout)
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while True:
                _check_cancelled(cancelled)
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0 and timeout != 0:
                    raise TimeoutError("capacité mémoire indisponible avant le délai")

                if self._reserved_bytes + estimated_bytes <= self.budget_bytes and (
                    not heavy or self._active_heavy < self.max_heavy
                ):
                    # Revalider juste avant la réservation pour ne pas admettre
                    # une demande dont le délai a expiré pendant le contrôle.
                    if deadline is not None and timeout != 0 and time.monotonic() >= deadline:
                        raise TimeoutError("capacité mémoire indisponible avant le délai")
                    self._reserved_bytes += estimated_bytes
                    if heavy:
                        self._active_heavy += 1
                    return ResourceLease(self, estimated_bytes, heavy)

                if remaining is not None and remaining <= 0:
                    raise TimeoutError("capacité mémoire indisponible avant le délai")

                if remaining is None:
                    wait_timeout = self.poll_interval if cancelled is not None else None
                elif cancelled is None:
                    wait_timeout = remaining
                else:
                    wait_timeout = min(self.poll_interval, remaining)
                self._condition.wait(wait_timeout)

    def _release(self, lease: ResourceLease) -> None:
        with self._condition:
            if lease._released:
                return
            lease._released = True
            self._reserved_bytes -= lease.estimated_bytes
            if lease.heavy:
                self._active_heavy -= 1
            self._condition.notify_all()

    def snapshot(self) -> dict[str, int]:
        with self._condition:
            return {
                "available_memory_bytes": self.available_memory_bytes,
                "budget_bytes": self.budget_bytes,
                "reserved_bytes": self._reserved_bytes,
                "remaining_bytes": self.budget_bytes - self._reserved_bytes,
                "active_heavy": self._active_heavy,
                "max_heavy": self.max_heavy,
            }


class SQLiteResourceGovernor(ResourceGovernor):
    """Gouverneur partagé entre processus via réservations transactionnelles SQLite."""

    def __init__(
        self,
        database_path: str | Path,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
        poll_interval: float = 0.02,
    ) -> None:
        super().__init__(
            available_memory_bytes,
            budget_fraction=budget_fraction,
            max_heavy=max_heavy,
            poll_interval=poll_interval,
        )
        self.database_path = Path(database_path)
        # Identifiant de récupération stable pour les réservations sans owner_id explicite.
        self.owner_id = uuid.uuid4().hex
        conn = self._connect(timeout=10.0)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS resource_reservation (
                    lease_id TEXT NOT NULL PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
            self._migrate_reservations(conn)
            conn.execute("BEGIN IMMEDIATE")
            try:
                reservation_columns = {
                    row[1] for row in conn.execute("PRAGMA table_info(resource_reservation)")
                }
                if "owner_id" not in reservation_columns:
                    conn.execute("ALTER TABLE resource_reservation ADD COLUMN owner_id TEXT")
                conn.execute("COMMIT")
            except BaseException as migration_error:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except BaseException as rollback_error:
                        migration_error.add_note(
                            "Échec du rollback après l'erreur d'ajout de owner_id : "
                            f"{rollback_error!r}"
                        )
                raise
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS resource_governor_config (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    available_memory_bytes INTEGER NOT NULL,
                    budget_bytes INTEGER NOT NULL,
                    max_heavy INTEGER NOT NULL
                )
                """
            )
            conn.execute("BEGIN IMMEDIATE")
            try:
                duplicate_singletons = conn.execute(
                    "SELECT COUNT(*) FROM resource_governor_config WHERE singleton = 1"
                ).fetchone()[0]
                if duplicate_singletons > 1:
                    raise RuntimeError(
                        "configuration du gouverneur invalide : plusieurs lignes singleton"
                    )
                config_columns = conn.execute(
                    "PRAGMA table_xinfo(resource_governor_config)"
                ).fetchall()
                actual_config_schema = [
                    (row[1], row[2].upper(), row[3], row[5]) for row in config_columns
                ]
                expected_config_schema = [
                    ("singleton", "INTEGER", 0, 1),
                    ("available_memory_bytes", "INTEGER", 1, 0),
                    ("budget_bytes", "INTEGER", 1, 0),
                    ("max_heavy", "INTEGER", 1, 0),
                ]
                if actual_config_schema != expected_config_schema:
                    raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
                config_triggers = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name = ?",
                    ("resource_governor_config",),
                ).fetchall()
                config_indexes = conn.execute(
                    "PRAGMA index_list(resource_governor_config)"
                ).fetchall()
                if config_triggers or any(index[3] != "pk" for index in config_indexes):
                    raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
                config_sql_row = conn.execute(
                    "SELECT sql FROM sqlite_master "
                    "WHERE type='table' AND name='resource_governor_config'"
                ).fetchone()
                config_sql = "" if config_sql_row is None else (config_sql_row[0] or "")
                if any(row[4] is not None or row[6] != 0 for row in config_columns):
                    raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
                config_table_options = conn.execute(
                    "PRAGMA table_list(resource_governor_config)"
                ).fetchone()
                if config_table_options is not None and (
                    config_table_options[4] or config_table_options[5]
                ):
                    raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
                config_sql_unquoted = _mask_sql_quoted_regions(_mask_sql_comments(config_sql))
                config_checks = list(
                    re.finditer(r"\bCHECK\s*\(", config_sql_unquoted, flags=re.IGNORECASE)
                )
                canonical_config_check = re.search(
                    r"\bCHECK\s*\(\s*\(*\s*singleton\s*=\s*1\s*\)*\s*\)",
                    config_sql_unquoted,
                    flags=re.IGNORECASE,
                )
                if len(config_checks) != 1 or canonical_config_check is None:
                    raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
                configurations = conn.execute(
                    "SELECT available_memory_bytes, budget_bytes, max_heavy "
                    "FROM resource_governor_config WHERE singleton = 1"
                ).fetchall()
                config = configurations[0] if configurations else None
                expected = (self.available_memory_bytes, self.budget_bytes, self.max_heavy)
                if config is None:
                    conn.execute(
                        "INSERT INTO resource_governor_config "
                        "(singleton, available_memory_bytes, budget_bytes, max_heavy) "
                        "VALUES (1, ?, ?, ?)",
                        expected,
                    )
                elif tuple(config) != expected:
                    raise ValueError(
                        "configuration du gouverneur différente de celle du superviseur"
                    )
                reserved_bytes, active_heavy = self._read_reservation_totals(conn)
                if reserved_bytes > self.budget_bytes or active_heavy > self.max_heavy:
                    raise RuntimeError(
                        "réservations persistées incohérentes : les limites mémoire "
                        "ou de tâches lourdes sont dépassées"
                    )
                conn.execute("COMMIT")
            except BaseException as configuration_error:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except BaseException as rollback_error:
                        configuration_error.add_note(
                            "Échec du rollback après l'erreur de configuration : "
                            f"{rollback_error!r}"
                        )
                raise
        except BaseException as initialization_error:
            try:
                conn.close()
            except BaseException as close_error:
                initialization_error.add_note(
                    "Échec de fermeture de la connexion après l'erreur "
                    f"d'initialisation : {close_error!r}"
                )
            raise
        else:
            try:
                conn.close()
            except BaseException as close_error:
                raise RuntimeError(
                    "initialisation SQLite validée, mais échec de fermeture de la connexion"
                ) from close_error

    @staticmethod
    def _external_reservation_dependencies(conn: sqlite3.Connection) -> list[str]:
        """Repère les vues et triggers externes qui dépendent de resource_reservation."""
        dependencies: set[str] = set()

        def authorize(
            action: int,
            argument_one: str | None,
            argument_two: str | None,
            database_name: str | None,
            source_name: str | None,
        ) -> int:
            del argument_two, database_name
            if (
                source_name is not None
                and argument_one is not None
                and argument_one.casefold() == "resource_reservation"
                and action
                in {
                    sqlite3.SQLITE_READ,
                    sqlite3.SQLITE_INSERT,
                    sqlite3.SQLITE_UPDATE,
                    sqlite3.SQLITE_DELETE,
                }
            ):
                dependencies.add(source_name)
            return sqlite3.SQLITE_OK

        def quoted(identifier: str) -> str:
            return '"' + identifier.replace('"', '""') + '"'

        conn.set_authorizer(authorize)
        try:
            views = conn.execute("SELECT name FROM sqlite_master WHERE type = 'view'").fetchall()
            view_names = {name.casefold() for (name,) in views}
            for (view_name,) in views:
                try:
                    # sqlite_master supplies the name; quoted() escapes it as an identifier.
                    conn.execute(f"EXPLAIN SELECT * FROM {quoted(view_name)}").fetchall()  # noqa: S608
                except sqlite3.Error as error:
                    raise RuntimeError(
                        "migration resource_reservation refusée : "
                        f"vue impossible à vérifier ({view_name})"
                    ) from error

            trigger_tables = conn.execute(
                "SELECT DISTINCT tbl_name FROM sqlite_master WHERE type = 'trigger'"
            ).fetchall()
            for (table_name,) in trigger_tables:
                columns = conn.execute(f"PRAGMA table_xinfo({quoted(table_name)})").fetchall()
                writable_columns = [row[1] for row in columns if row[6] == 0]
                if not writable_columns:
                    raise RuntimeError(
                        "migration resource_reservation refusée : "
                        f"table de trigger impossible à vérifier ({table_name})"
                    )
                assignments = ", ".join(
                    f"{quoted(column)} = {quoted(column)}" for column in writable_columns
                )
                statements = (
                    f"EXPLAIN INSERT INTO {quoted(table_name)} DEFAULT VALUES",
                    f"EXPLAIN UPDATE {quoted(table_name)} SET {assignments} WHERE 0",  # noqa: S608
                    f"EXPLAIN DELETE FROM {quoted(table_name)} WHERE 0",  # noqa: S608
                )
                for statement in statements:
                    try:
                        conn.execute(statement).fetchall()
                    except sqlite3.Error as error:
                        if (
                            table_name.casefold() in view_names
                            and "cannot modify" in str(error).casefold()
                            and "because it is a view" in str(error).casefold()
                        ):
                            continue
                        raise RuntimeError(
                            "migration resource_reservation refusée : "
                            f"trigger impossible à vérifier sur {table_name}"
                        ) from error
        finally:
            conn.set_authorizer(None)

        return sorted(dependencies)

    @staticmethod
    def _migrate_reservations(conn: sqlite3.Connection) -> None:
        """Valide et migre le schéma sous un verrou d'écriture SQLite."""
        conn.execute("BEGIN IMMEDIATE")
        try:
            SQLiteResourceGovernor._migrate_reservations_locked(conn)
            conn.execute("COMMIT")
        except BaseException as migration_error:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except BaseException as rollback_error:
                    migration_error.add_note(
                        f"Échec du rollback après l'erreur de migration : {rollback_error!r}"
                    )
            raise

    @staticmethod
    def _migrate_reservations_locked(conn: sqlite3.Connection) -> None:
        """Effectue les contrôles et la migration pendant la transaction."""
        row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()
        sql = "" if row is None else (row[0] or "")
        sql_without_comments = _mask_sql_comments(sql)
        if _has_nondefault_collation(sql_without_comments):
            raise RuntimeError(
                "schéma resource_reservation non pris en charge : "
                "collation de colonne non prise en charge"
            )
        custom_triggers = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='trigger' AND tbl_name='resource_reservation'"
        ).fetchall()
        indexes = conn.execute("PRAGMA index_list(resource_reservation)").fetchall()
        non_primary_indexes = [item for item in indexes if item[3] != "pk"]
        if non_primary_indexes or custom_triggers:
            raise RuntimeError(
                "schéma resource_reservation non pris en charge : "
                "index, contrainte UNIQUE ou trigger personnalisé détecté"
            )

        # SQLite n'expose pas les contraintes CHECK via PRAGMA. Extraire leurs
        # expressions pour s'assurer que la reconstruction ne supprime aucune
        # règle personnalisée portée par l'ancienne table.
        check_expressions: list[str] = []
        for match in re.finditer(r"\bCHECK\s*\(", sql_without_comments, flags=re.IGNORECASE):
            opening = match.end() - 1
            depth = 0
            quote: str | None = None
            expression_end: int | None = None
            position = opening
            while position < len(sql_without_comments):
                char = sql_without_comments[position]
                if quote is not None:
                    if char == quote:
                        if (
                            quote != "]"
                            and position + 1 < len(sql_without_comments)
                            and sql_without_comments[position + 1] == quote
                        ):
                            position += 2
                            continue
                        quote = None
                    position += 1
                    continue
                if char in {"'", '"', "`"}:
                    quote = char
                    position += 1
                    continue
                if char == "[":
                    quote = "]"
                    position += 1
                    continue
                if char == "(":
                    depth += 1
                elif char == ")":
                    depth -= 1
                    if depth == 0:
                        expression_end = position
                        break
                position += 1
            if expression_end is None:
                raise RuntimeError(
                    "migration resource_reservation refusée : contrainte CHECK illisible"
                )
            expression = sql_without_comments[opening + 1 : expression_end]
            normalized = re.sub(r"""["`\[\]]""", "", expression)
            normalized = re.sub(r"\s+", "", normalized).lower()
            while normalized.startswith("(") and normalized.endswith(")"):
                normalized = normalized[1:-1]
            check_expressions.append(normalized)

        legacy_check = re.search(
            r"""CHECK\s*\(\s*\(*\s*["\x60\[]?estimated_bytes["\x60\]]?\s*>\s*0\s*\)*\s*\)""",
            sql_without_comments,
            flags=re.IGNORECASE,
        )
        if legacy_check is None:
            expected_checks = {"estimated_bytes>=0", "heavyin(0,1)"}
        else:
            expected_checks = {"estimated_bytes>0", "heavyin(0,1)"}
        if len(check_expressions) != 2 or set(check_expressions) != expected_checks:
            if legacy_check is None:
                raise RuntimeError(
                    "schéma resource_reservation non pris en charge : contraintes CHECK invalides"
                )
            raise RuntimeError(
                "migration resource_reservation refusée : contrainte CHECK personnalisée"
            )

        table_options = conn.execute("PRAGMA table_list(resource_reservation)").fetchone()
        if table_options is not None and table_options[4]:
            raise RuntimeError(
                "migration resource_reservation refusée : option WITHOUT ROWID non prise en charge"
            )
        if table_options is not None and table_options[5]:
            raise RuntimeError(
                "migration resource_reservation refusée : option STRICT non prise en charge"
            )

        foreign_keys = conn.execute("PRAGMA foreign_key_list(resource_reservation)").fetchall()
        if foreign_keys:
            raise RuntimeError(
                "migration resource_reservation refusée : clé étrangère non prise en charge"
            )

        sql_without_comments_or_quotes = _mask_sql_quoted_regions(sql_without_comments)
        not_null_conflict = re.search(
            r"\bNOT\s+NULL\s+ON\s+CONFLICT\s+"
            r"(?:ROLLBACK|ABORT|FAIL|IGNORE|REPLACE)\b",
            sql_without_comments_or_quotes,
            flags=re.IGNORECASE,
        )
        if not_null_conflict is not None:
            raise RuntimeError(
                "migration resource_reservation refusée : "
                "politique de conflit NOT NULL non prise en charge"
            )

        primary_key_conflict = re.search(
            r"\bPRIMARY\s+KEY\b(?:\s*\([^)]*\))?(?:\s+(?:ASC|DESC))?"
            r"\s+ON\s+CONFLICT\s+(?:ROLLBACK|FAIL|IGNORE|REPLACE)\b",
            sql_without_comments_or_quotes,
            flags=re.IGNORECASE,
        )
        if primary_key_conflict is not None:
            raise RuntimeError(
                "migration resource_reservation refusée : "
                "politique de conflit de clé primaire non prise en charge"
            )

        table_info = conn.execute("PRAGMA table_info(resource_reservation)").fetchall()
        table_xinfo = conn.execute("PRAGMA table_xinfo(resource_reservation)").fetchall()
        if any(item[4] is not None for item in table_info) or any(
            item[6] != 0 for item in table_xinfo
        ):
            raise RuntimeError(
                "migration resource_reservation refusée : valeur par défaut "
                "ou colonne générée non prise en charge"
            )

        columns = {item[1] for item in table_info}
        required_columns = {"lease_id", "estimated_bytes", "heavy"}
        allowed_columns = required_columns | {"owner_id"}
        if not required_columns.issubset(columns) or not columns.issubset(allowed_columns):
            raise RuntimeError(
                "migration resource_reservation refusée : schéma de colonnes non pris en charge"
            )

        expected_types = {
            "lease_id": "TEXT",
            "estimated_bytes": "INTEGER",
            "heavy": "INTEGER",
            "owner_id": "TEXT",
        }
        declared_types = {item[1]: item[2].upper() for item in table_info}
        if any(declared_types[name] != expected_types[name] for name in columns):
            raise RuntimeError(
                "migration resource_reservation refusée : type de colonne non pris en charge"
            )

        expected_nullability = {
            "lease_id": 1,
            "estimated_bytes": 1,
            "heavy": 1,
            "owner_id": 0,
        }
        declared_nullability = {item[1]: item[3] for item in table_info}
        invalid_lease_nullability = declared_nullability["lease_id"] not in {0, 1}
        if invalid_lease_nullability or any(
            declared_nullability[name] != expected_nullability[name]
            for name in columns
            if name != "lease_id"
        ):
            raise RuntimeError(
                "migration resource_reservation refusée : "
                "nullabilité de colonne non prise en charge"
            )

        primary_key_columns = [item[1] for item in table_info if item[5] > 0]
        if primary_key_columns != ["lease_id"]:
            raise RuntimeError(
                "migration resource_reservation refusée : clé primaire non prise en charge"
            )

        indexes = conn.execute("PRAGMA index_list(resource_reservation)").fetchall()
        non_primary_indexes = [item for item in indexes if item[3] != "pk"]
        primary_indexes = [item for item in indexes if item[3] == "pk"]
        for index in primary_indexes:
            index_name = index[1].replace('"', '""')
            index_columns = conn.execute(f'PRAGMA index_xinfo("{index_name}")').fetchall()
            if any(item[5] == 1 and item[3] != 0 for item in index_columns):
                raise RuntimeError(
                    "migration resource_reservation refusée : ordre de clé primaire "
                    "non pris en charge"
                )
            if any(item[5] == 1 and (item[4] or "").upper() != "BINARY" for item in index_columns):
                raise RuntimeError(
                    "migration resource_reservation refusée : collation de clé primaire "
                    "non prise en charge"
                )

        custom_triggers = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='trigger' AND tbl_name='resource_reservation'"
        ).fetchall()
        if non_primary_indexes or custom_triggers:
            raise RuntimeError(
                "migration resource_reservation refusée : index, contrainte UNIQUE "
                "ou trigger personnalisé détecté"
            )

        if "owner_id" in columns:
            invalid_storage = conn.execute(
                "SELECT 1 FROM resource_reservation WHERE "
                "typeof(lease_id) != 'text' OR lease_id = '' "
                "OR typeof(estimated_bytes) != 'integer' OR estimated_bytes < 0 "
                "OR typeof(heavy) != 'integer' OR heavy NOT IN (0, 1) "
                "OR (owner_id IS NOT NULL AND "
                "(typeof(owner_id) != 'text' OR owner_id = '')) "
                "LIMIT 1"
            ).fetchone()
        else:
            invalid_storage = conn.execute(
                "SELECT 1 FROM resource_reservation WHERE "
                "typeof(lease_id) != 'text' OR lease_id = '' "
                "OR typeof(estimated_bytes) != 'integer' OR estimated_bytes < 0 "
                "OR typeof(heavy) != 'integer' OR heavy NOT IN (0, 1) "
                "LIMIT 1"
            ).fetchone()
        if invalid_storage is not None:
            raise RuntimeError(
                "schéma resource_reservation non pris en charge : "
                "valeurs ou types de stockage des réservations invalides"
            )

        needs_reconstruction = (
            legacy_check is not None or declared_nullability["lease_id"] == 0
        )
        if not needs_reconstruction:
            return

        reservation_references: list[str] = []
        external_tables = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "AND name != 'resource_reservation'"
        ).fetchall()
        for (external_table_name,) in external_tables:
            quoted_table = '"' + external_table_name.replace('"', '""') + '"'
            foreign_keys = conn.execute(f"PRAGMA foreign_key_list({quoted_table})").fetchall()
            if any(
                str(foreign_key[2]).casefold() == "resource_reservation"
                for foreign_key in foreign_keys
            ):
                reservation_references.append(external_table_name)
        if reservation_references:
            raise RuntimeError(
                "migration resource_reservation refusée : "
                "clé étrangère entrante détectée dans " + ", ".join(sorted(reservation_references))
            )

        external_dependencies = SQLiteResourceGovernor._external_reservation_dependencies(conn)
        if external_dependencies:
            raise RuntimeError(
                "migration resource_reservation refusée : "
                "dépendance externe détectée dans " + ", ".join(external_dependencies)
            )

        temp_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation_v2'"
        ).fetchone()
        if temp_table is not None:
            raise RuntimeError(
                "migration resource_reservation refusée : resource_reservation_v2 existe déjà"
            )

        if "owner_id" in columns:
            conn.execute(
                """
                CREATE TABLE resource_reservation_v2 (
                    lease_id TEXT NOT NULL PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
            conn.execute(
                "INSERT INTO resource_reservation_v2 "
                "(lease_id, estimated_bytes, heavy, owner_id) "
                "SELECT lease_id, estimated_bytes, heavy, owner_id "
                "FROM resource_reservation"
            )
        else:
            conn.execute(
                """
                CREATE TABLE resource_reservation_v2 (
                    lease_id TEXT NOT NULL PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1))
                )
                """
            )
            conn.execute(
                "INSERT INTO resource_reservation_v2 "
                "(lease_id, estimated_bytes, heavy) "
                "SELECT lease_id, estimated_bytes, heavy FROM resource_reservation"
            )
        conn.execute("DROP TABLE resource_reservation")
        conn.execute("ALTER TABLE resource_reservation_v2 RENAME TO resource_reservation")

    def _connect(self, *, timeout: float) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.database_path), timeout=max(0.0, timeout), isolation_level=None
        )
        try:
            conn.execute(f"PRAGMA busy_timeout={int(max(0.0, timeout) * 1000)}")
        except BaseException as setup_error:
            try:
                conn.close()
            except BaseException as close_error:
                setup_error.add_note(
                    "Échec de fermeture de la connexion après l'erreur "
                    f"de configuration SQLite : {close_error!r}"
                )
            raise
        return conn

    def _validate_persisted_config(self, conn: sqlite3.Connection) -> None:
        """Refuse toute divergence de configuration après l'ouverture du gouverneur."""
        configurations = conn.execute(
            "SELECT available_memory_bytes, budget_bytes, max_heavy "
            "FROM resource_governor_config WHERE singleton = 1"
        ).fetchall()
        expected = (self.available_memory_bytes, self.budget_bytes, self.max_heavy)
        if len(configurations) != 1 or tuple(configurations[0]) != expected:
            raise RuntimeError("configuration persistée du gouverneur modifiée ou incohérente")

    @staticmethod
    def _read_reservation_totals(conn: sqlite3.Connection) -> tuple[int, int]:
        """Lit des compteurs cohérents et refuse toute réservation persistée invalide."""
        try:
            reserved_bytes, active_heavy, invalid_rows = conn.execute(
                "SELECT COALESCE(SUM(estimated_bytes), 0), "
                "COALESCE(SUM(heavy), 0), "
                "COALESCE(SUM(CASE WHEN "
                "typeof(lease_id) != 'text' OR lease_id = '' "
                "OR typeof(estimated_bytes) != 'integer' OR estimated_bytes < 0 "
                "OR typeof(heavy) != 'integer' OR heavy NOT IN (0, 1) "
                "OR (owner_id IS NOT NULL AND "
                "(typeof(owner_id) != 'text' OR owner_id = '')) "
                "THEN 1 ELSE 0 END), 0) "
                "FROM resource_reservation"
            ).fetchone()
        except sqlite3.OperationalError as error:
            if "integer overflow" in str(error).casefold():
                raise RuntimeError(
                    "réservations persistées incohérentes : dépassement des compteurs SQLite"
                ) from error
            raise
        if invalid_rows:
            raise RuntimeError("réservations persistées incohérentes : valeurs ou types invalides")
        return int(reserved_bytes), int(active_heavy)

    @staticmethod
    def _is_locked_error(error: sqlite3.OperationalError) -> bool:
        message = str(error).lower()
        return "locked" in message or "busy" in message

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        owner_id: str | None = None,
        cancelled: CancellationCheck | None = None,
    ) -> ResourceLease:
        _validate_request(estimated_bytes, heavy, timeout)
        if owner_id is not None and (not isinstance(owner_id, str) or not owner_id):
            raise ValueError("owner_id doit être une chaîne non vide ou None")
        effective_owner_id = self.owner_id if owner_id is None else owner_id
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout

        def check_deadline() -> None:
            # timeout=0 signifie « essayer immédiatement sans attendre » :
            # une admission disponible reste possible, mais un verrou ne sera pas attendu.
            if (
                timeout is not None
                and timeout > 0
                and deadline is not None
                and time.monotonic() >= deadline
            ):
                raise TimeoutError("délai global d'admission SQLite dépassé")

        lease_id = uuid.uuid4().hex
        lock_wait_observed = False
        first_attempt = True
        while True:
            _check_cancelled(cancelled)
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0 and not first_attempt:
                detail = "verrou SQLite" if lock_wait_observed else "capacité mémoire"
                raise TimeoutError(f"{detail} indisponible avant le délai")
            connect_timeout = (
                self.poll_interval
                if remaining is None
                else max(0.0, min(self.poll_interval, remaining))
            )
            first_attempt = False
            conn = self._connect(timeout=connect_timeout)
            committed = False
            commit_outcome_ambiguous = False
            cancellation_check_active = False
            try:
                conn.execute("BEGIN IMMEDIATE")
                check_deadline()
                self._validate_persisted_config(conn)
                reserved, active_heavy = self._read_reservation_totals(conn)
                if reserved > self.budget_bytes or active_heavy > self.max_heavy:
                    raise RuntimeError(
                        "réservations persistées incohérentes : les limites mémoire "
                        "ou de tâches lourdes sont dépassées"
                    )
                check_deadline()
                if reserved + estimated_bytes <= self.budget_bytes and (
                    not heavy or active_heavy < self.max_heavy
                ):
                    conn.execute(
                        "INSERT INTO resource_reservation "
                        "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
                        (lease_id, estimated_bytes, int(heavy), effective_owner_id),
                    )
                    check_deadline()
                    cancellation_check_active = True
                    _check_cancelled(cancelled)
                    cancellation_check_active = False
                    # COMMIT est le point de validation de l'admission.
                    # Une annulation observée avant COMMIT annule la transaction ; après COMMIT,
                    # le bail est acquis et doit être libéré par son appelant.
                    try:
                        conn.execute("COMMIT")
                    except BaseException:
                        commit_outcome_ambiguous = not conn.in_transaction
                        raise
                    committed = True
                    check_deadline()
                    lease = ResourceLease(self, estimated_bytes, heavy)
                    lease._lease_id = lease_id
                    return lease
                conn.execute("ROLLBACK")
            except AdmissionCancelledError as cancellation_error:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except BaseException as rollback_error:
                        cancellation_error.add_note(
                            "Échec du rollback après l'annulation de l'admission : "
                            f"{rollback_error!r}"
                        )
                raise
            except sqlite3.OperationalError as error:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except BaseException as rollback_error:
                        error.add_note(
                            "Échec du rollback après l'erreur SQLite d'admission : "
                            f"{rollback_error!r}"
                        )
                if commit_outcome_ambiguous or cancellation_check_active:
                    raise
                if not self._is_locked_error(error):
                    raise
                _check_cancelled(cancelled)
                lock_wait_observed = True
            except BaseException as admission_error:
                if conn.in_transaction:
                    try:
                        conn.execute("ROLLBACK")
                    except BaseException as rollback_error:
                        admission_error.add_note(
                            f"Échec du rollback après l'erreur d'admission : {rollback_error!r}"
                        )
                raise
            finally:
                active_error = sys.exception()
                close_error: BaseException | None = None
                try:
                    conn.close()
                except BaseException as error:
                    close_error = error

                cleanup_required = (
                    committed and (active_error is not None or close_error is not None)
                ) or (commit_outcome_ambiguous and active_error is not None)
                if cleanup_required:
                    try:
                        cleanup_conn = self._connect(timeout=self.poll_interval)
                        try:
                            cleanup_conn.execute(
                                "DELETE FROM resource_reservation WHERE lease_id = ?",
                                (lease_id,),
                            )
                        finally:
                            cleanup_error = sys.exception()
                            try:
                                cleanup_conn.close()
                            except BaseException as cleanup_close_error:
                                if cleanup_error is not None:
                                    cleanup_error.add_note(
                                        "Échec de fermeture de la connexion de nettoyage "
                                        f"après l'erreur de suppression : {cleanup_close_error!r}"
                                    )
                                else:
                                    raise
                    except BaseException as cleanup_error:
                        error_to_preserve = active_error or close_error
                        if error_to_preserve is not None:
                            error_to_preserve.add_note(
                                "Échec du nettoyage de la réservation après résultat "
                                f"ambigu de l'admission : {cleanup_error!r}"
                            )

                if close_error is not None:
                    if active_error is not None:
                        active_error.add_note(
                            "Échec de fermeture de la connexion après l'erreur "
                            f"d'admission : {close_error!r}"
                        )
                    else:
                        raise close_error

            _check_cancelled(cancelled)
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                detail = "verrou SQLite" if lock_wait_observed else "capacité mémoire"
                raise TimeoutError(f"{detail} indisponible avant le délai")
            time.sleep(
                self.poll_interval if remaining is None else min(self.poll_interval, remaining)
            )

    def _release(self, lease: ResourceLease) -> None:
        lease_id = getattr(lease, "_lease_id", None)
        if lease_id is None or lease._released:
            return
        conn = self._connect(timeout=self.poll_interval)
        try:
            conn.execute("DELETE FROM resource_reservation WHERE lease_id = ?", (lease_id,))
        finally:
            active_error = sys.exception()
            try:
                conn.close()
            except BaseException as close_error:
                if active_error is not None:
                    active_error.add_note(
                        "Échec de fermeture de la connexion après l'erreur "
                        f"de libération : {close_error!r}"
                    )
                else:
                    raise
        lease._released = True

    def release_owner(self, owner_id: str) -> int:
        """Libère les réservations d'un propriétaire après confirmation de sa mort.

        owner_id doit être unique à l'échelle de tous les processus pendant la durée
        de vie du worker. Le réutiliser entre processus permettrait une purge croisée.
        """
        if not isinstance(owner_id, str) or not owner_id:
            raise ValueError("owner_id doit être une chaîne non vide")
        conn = self._connect(timeout=10.0)
        try:
            cursor = conn.execute(
                "DELETE FROM resource_reservation WHERE owner_id = ?", (owner_id,)
            )
            return cursor.rowcount
        finally:
            active_error = sys.exception()
            try:
                conn.close()
            except BaseException as close_error:
                if active_error is not None:
                    active_error.add_note(
                        "Échec de fermeture de la connexion après l'erreur "
                        f"de nettoyage du propriétaire : {close_error!r}"
                    )
                else:
                    raise

    def snapshot(self) -> dict[str, int]:
        conn = self._connect(timeout=10.0)
        try:
            conn.execute("BEGIN")
            self._validate_persisted_config(conn)
            reserved, active_heavy = self._read_reservation_totals(conn)
            if reserved > self.budget_bytes or active_heavy > self.max_heavy:
                raise RuntimeError(
                    "réservations persistées incohérentes : les limites mémoire "
                    "ou de tâches lourdes sont dépassées"
                )
            conn.execute("COMMIT")
        finally:
            active_error = sys.exception()
            try:
                conn.close()
            except BaseException as close_error:
                if active_error is not None:
                    active_error.add_note(
                        "Échec de fermeture de la connexion après l'erreur "
                        f"de lecture de l'instantané : {close_error!r}"
                    )
                else:
                    raise
        return {
            "available_memory_bytes": self.available_memory_bytes,
            "budget_bytes": self.budget_bytes,
            "reserved_bytes": reserved,
            "remaining_bytes": self.budget_bytes - reserved,
            "active_heavy": active_heavy,
            "max_heavy": self.max_heavy,
        }
