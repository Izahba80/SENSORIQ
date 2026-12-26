"""Gouverneur mémoire expérimental du spike S2 (architecture v2.0, §6.6).

Les réservations représentent les estimations déclarées par les modules, pas une mesure du RSS.
Les attentes peuvent être limitées par délai et interrompues par le demandeur.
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
from contextlib import suppress
from pathlib import Path
from typing import Self

_WAIT_POLL_INTERVAL_S = 0.05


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


class ResourceAdmissionCancelledError(RuntimeError):
    """L'admission a été interrompue par une demande d'annulation."""


def _validate_acquire_arguments(
    estimated_bytes: int,
    heavy: bool,
    timeout: float | None,
) -> None:
    if type(estimated_bytes) is not int or estimated_bytes < 0:
        raise ValueError("estimated_bytes doit être un entier positif ou nul")
    if type(heavy) is not bool:
        raise ValueError("heavy doit être un booléen")
    if timeout is not None and (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout < 0
    ):
        raise ValueError("timeout doit être un nombre fini positif ou nul")


def _check_cancelled(cancel_check: Callable[[], bool] | None) -> None:
    if cancel_check is not None and cancel_check():
        raise ResourceAdmissionCancelledError("admission mémoire annulée")


def _is_sqlite_busy(error: sqlite3.OperationalError) -> bool:
    code = getattr(error, "sqlite_errorcode", None)
    if isinstance(code, int):
        base_code = code & 0xFF
        if base_code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return True
    message = str(error).lower()
    return "locked" in message or "busy" in message


class ResourceLease:
    """Réservation mémoire et, si nécessaire, un créneau d'exécution lourde."""

    def __init__(self, governor: ResourceGovernor, estimated_bytes: int, heavy: bool) -> None:
        self._governor = governor
        self.estimated_bytes = estimated_bytes
        self.heavy = heavy
        self._released = False
        self._lease_id: str | None = None

    def release(self) -> None:
        """Libère la réservation une seule fois."""
        self._governor._release(self)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.release()


class ResourceGovernor:
    """Admission atomique selon le budget mémoire et le nombre de tâches lourdes."""

    def __init__(
        self,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
    ) -> None:
        if type(available_memory_bytes) is not int or available_memory_bytes <= 0:
            raise ValueError("available_memory_bytes doit être un entier positif")
        if (
            isinstance(budget_fraction, bool)
            or not isinstance(budget_fraction, (int, float))
            or not math.isfinite(budget_fraction)
            or not 0 < budget_fraction <= 1
        ):
            raise ValueError("budget_fraction doit être dans ]0, 1]")
        if type(max_heavy) is not int or max_heavy < 0:
            raise ValueError("max_heavy doit être un entier positif ou nul")

        self.available_memory_bytes = available_memory_bytes
        self.budget_bytes = int(available_memory_bytes * budget_fraction)
        self.max_heavy = max_heavy
        self._reserved_bytes = 0
        self._active_heavy = 0
        self._condition = threading.Condition()

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        owner_id: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ResourceLease:
        """Attend une capacité puis réserve mémoire et créneau atomiquement.

        Une estimation de zéro octet est valide. Le drapeau heavy reste indépendant :
        une tâche lourde de zéro octet réserve toujours un créneau lourd.
        """
        _validate_acquire_arguments(estimated_bytes, heavy, timeout)
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")

        deadline = None if timeout is None else time.monotonic() + timeout
        with self._condition:
            while True:
                _check_cancelled(cancel_check)
                memory_available = self._reserved_bytes + estimated_bytes <= self.budget_bytes
                heavy_available = not heavy or self._active_heavy < self.max_heavy
                if memory_available and heavy_available:
                    self._reserved_bytes += estimated_bytes
                    if heavy:
                        self._active_heavy += 1
                    return ResourceLease(self, estimated_bytes, heavy)

                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    raise TimeoutError("capacité mémoire indisponible avant le délai")
                wait_for = (
                    _WAIT_POLL_INTERVAL_S
                    if remaining is None
                    else min(_WAIT_POLL_INTERVAL_S, remaining)
                )
                self._condition.wait(wait_for)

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
        """Retourne un instantané cohérent des réservations courantes."""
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
    """Gouverneur partagé entre processus via réservations transactionnelles SQLite.

    BEGIN IMMEDIATE sérialise le contrôle du budget et l'insertion de réservation. Les attentes
    de verrou sont courtes et répétées afin de respecter le délai et de vérifier l'annulation.
    """

    def __init__(
        self,
        database_path: str | Path,
        available_memory_bytes: int,
        *,
        budget_fraction: float = 0.60,
        max_heavy: int = 2,
        poll_interval: float = 0.02,
        sqlite_busy_timeout_s: float = 0.25,
        sqlite_release_timeout_s: float = 5.0,
    ) -> None:
        super().__init__(
            available_memory_bytes,
            budget_fraction=budget_fraction,
            max_heavy=max_heavy,
        )
        if (
            isinstance(poll_interval, bool)
            or not isinstance(poll_interval, (int, float))
            or not math.isfinite(poll_interval)
            or poll_interval <= 0
        ):
            raise ValueError("poll_interval doit être un nombre fini strictement positif")
        if (
            isinstance(sqlite_busy_timeout_s, bool)
            or not isinstance(sqlite_busy_timeout_s, (int, float))
            or not math.isfinite(sqlite_busy_timeout_s)
            or sqlite_busy_timeout_s < 0
        ):
            raise ValueError("sqlite_busy_timeout_s doit être un nombre fini positif ou nul")
        if (
            isinstance(sqlite_release_timeout_s, bool)
            or not isinstance(sqlite_release_timeout_s, (int, float))
            or not math.isfinite(sqlite_release_timeout_s)
            or sqlite_release_timeout_s <= 0
        ):
            raise ValueError("sqlite_release_timeout_s doit être fini et strictement positif")

        self.database_path = Path(database_path)
        self.poll_interval = float(poll_interval)
        self.sqlite_busy_timeout_s = float(sqlite_busy_timeout_s)
        self.sqlite_release_timeout_s = float(sqlite_release_timeout_s)

        conn = self._connect_for_initialization()
        try:
            self._ensure_reservation_schema(conn)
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
            self._validate_configuration_schema(conn)
            config = conn.execute(
                "SELECT available_memory_bytes, budget_bytes, max_heavy "
                "FROM resource_governor_config WHERE singleton = 1"
            ).fetchone()
            expected = (self.available_memory_bytes, self.budget_bytes, self.max_heavy)
            if config is None:
                conn.execute(
                    "INSERT INTO resource_governor_config "
                    "(singleton, available_memory_bytes, budget_bytes, max_heavy) "
                    "VALUES (1, ?, ?, ?)",
                    expected,
                )
            elif tuple(config) != expected:
                raise ValueError("configuration du gouverneur différente de celle du superviseur")
            conn.execute("COMMIT")
        except BaseException as initialization_error:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except BaseException as rollback_error:
                    initialization_error.add_note(
                        "Échec du rollback après l'erreur d'initialisation SQLite : "
                        f"{rollback_error!r}"
                    )
            raise
        finally:
            active_error = sys.exception()
            try:
                conn.close()
            except BaseException as close_error:
                if active_error is not None:
                    active_error.add_note(
                        "Échec de fermeture de la connexion après l'erreur "
                        f"d'initialisation SQLite : {close_error!r}"
                    )
                else:
                    raise

    @staticmethod
    def _ensure_reservation_schema(conn: sqlite3.Connection) -> None:
        """Crée le schéma neuf puis valide/migre toute table existante sans perte."""
        table = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()
        if table is None:
            conn.execute(
                """
                CREATE TABLE resource_reservation (
                    lease_id TEXT NOT NULL PRIMARY KEY,
                    estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0),
                    heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)),
                    owner_id TEXT
                )
                """
            )
        SQLiteResourceGovernor._migrate_reservations_locked(conn)

    @staticmethod
    def _validate_configuration_schema(conn: sqlite3.Connection) -> None:
        """Refuse les schémas SQLite de configuration non canoniques."""
        duplicate_singletons = conn.execute(
            "SELECT COUNT(*) FROM resource_governor_config WHERE singleton = 1"
        ).fetchone()[0]
        if duplicate_singletons > 1:
            raise RuntimeError("configuration du gouverneur invalide : plusieurs lignes singleton")

        config_columns = conn.execute("PRAGMA table_xinfo(resource_governor_config)").fetchall()
        actual_schema = [(row[1], row[2].upper(), row[3], row[5]) for row in config_columns]
        expected_schema = [
            ("singleton", "INTEGER", 0, 1),
            ("available_memory_bytes", "INTEGER", 1, 0),
            ("budget_bytes", "INTEGER", 1, 0),
            ("max_heavy", "INTEGER", 1, 0),
        ]
        if actual_schema != expected_schema:
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        if any(row[4] is not None or row[6] != 0 for row in config_columns):
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        table_options = conn.execute("PRAGMA table_list(resource_governor_config)").fetchone()
        if table_options is not None and (table_options[4] or table_options[5]):
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        if conn.execute("PRAGMA foreign_key_list(resource_governor_config)").fetchall():
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        indexes = conn.execute("PRAGMA index_list(resource_governor_config)").fetchall()
        if any(index[3] != "pk" for index in indexes):
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")
        for index in indexes:
            if index[3] != "pk":
                continue
            quoted_name = index[1].replace('"', '""')
            index_columns = conn.execute(f'PRAGMA index_xinfo("{quoted_name}")').fetchall()
            if any(
                item[5] == 1 and (item[3] != 0 or (item[4] or "").upper() != "BINARY")
                for item in index_columns
            ):
                raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        triggers = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = ?",
            ("resource_governor_config",),
        ).fetchall()
        if triggers:
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        config_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = 'resource_governor_config'"
        ).fetchone()
        config_sql = "" if config_sql_row is None else (config_sql_row[0] or "")
        if _has_nondefault_collation(config_sql):
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

        normalized_sql = _mask_sql_quoted_regions(_mask_sql_comments(config_sql))
        checks = list(re.finditer(r"\bCHECK\s*\(", normalized_sql, flags=re.IGNORECASE))
        canonical_check = re.search(
            r"\bCHECK\s*\(\s*\(*\s*singleton\s*=\s*1\s*\)*\s*\)",
            normalized_sql,
            flags=re.IGNORECASE,
        )
        if len(checks) != 1 or canonical_check is None:
            raise RuntimeError("schéma de configuration du gouverneur non pris en charge")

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

        needs_reconstruction = legacy_check is not None or declared_nullability["lease_id"] == 0
        if not needs_reconstruction:
            if "owner_id" not in columns:
                conn.execute("ALTER TABLE resource_reservation ADD COLUMN owner_id TEXT")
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

        legacy_temp_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation_next'"
        ).fetchone()
        if legacy_temp_table is not None:
            raise RuntimeError(
                "migration resource_reservation refusée : resource_reservation_next existe déjà"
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
        if "owner_id" not in columns:
            conn.execute("ALTER TABLE resource_reservation ADD COLUMN owner_id TEXT")

    def _connect(self, *, busy_timeout_s: float | None = None) -> sqlite3.Connection:
        timeout = self.sqlite_busy_timeout_s if busy_timeout_s is None else busy_timeout_s
        conn = sqlite3.connect(
            str(self.database_path),
            timeout=timeout,
            isolation_level=None,
        )
        conn.execute(f"PRAGMA busy_timeout={max(0, int(timeout * 1000))}")
        return conn

    def _connect_for_initialization(self) -> sqlite3.Connection:
        """Attend un verrou d'initialisation concurrent pendant une durée bornée."""
        deadline = time.monotonic() + 5.0
        while True:
            connection = self._connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                return connection
            except sqlite3.OperationalError as error:
                connection.close()
                if not _is_sqlite_busy(error):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                time.sleep(min(self.poll_interval, remaining))

    def acquire(
        self,
        estimated_bytes: int,
        *,
        heavy: bool = False,
        timeout: float | None = None,
        owner_id: str | None = None,
        cancel_check: Callable[[], bool] | None = None,
    ) -> ResourceLease:
        _validate_acquire_arguments(estimated_bytes, heavy, timeout)
        if estimated_bytes > self.budget_bytes:
            raise ValueError("estimation supérieure au budget mémoire global")
        if heavy and self.max_heavy == 0:
            raise ValueError("aucune exécution lourde n'est autorisée")
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id doit être une chaîne non vide")

        deadline = None if timeout is None else time.monotonic() + timeout
        lease_id = uuid.uuid4().hex
        last_busy_error: sqlite3.OperationalError | None = None

        while True:
            _check_cancelled(cancel_check)
            remaining = None if deadline is None else max(0.0, deadline - time.monotonic())
            busy_timeout = min(self.sqlite_busy_timeout_s, self.poll_interval)
            if remaining is not None:
                busy_timeout = min(busy_timeout, remaining)

            conn = self._connect(busy_timeout_s=busy_timeout)
            try:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    reserved, active_heavy = conn.execute(
                        "SELECT COALESCE(SUM(estimated_bytes), 0), "
                        "COALESCE(SUM(heavy), 0) FROM resource_reservation"
                    ).fetchone()
                    if reserved + estimated_bytes <= self.budget_bytes and (
                        not heavy or active_heavy < self.max_heavy
                    ):
                        conn.execute(
                            "INSERT INTO resource_reservation "
                            "(lease_id, estimated_bytes, heavy, owner_id) VALUES (?, ?, ?, ?)",
                            (lease_id, estimated_bytes, int(heavy), owner_id),
                        )
                        conn.execute("COMMIT")
                        lease = ResourceLease(self, estimated_bytes, heavy)
                        lease._lease_id = lease_id
                        return lease
                    conn.execute("ROLLBACK")
                except sqlite3.OperationalError as exc:
                    if not _is_sqlite_busy(exc):
                        raise
                    last_busy_error = exc
                    if conn.in_transaction:
                        with suppress(sqlite3.Error):
                            conn.execute("ROLLBACK")
            finally:
                conn.close()

            _check_cancelled(cancel_check)
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                raise TimeoutError("verrou ou capacité SQLite indisponible avant le délai") from (
                    last_busy_error
                )
            wait_for = (
                self.poll_interval if remaining is None else min(self.poll_interval, remaining)
            )
            time.sleep(wait_for)

    def _delete_with_busy_retry(
        self,
        statement: str,
        parameters: tuple[str, ...],
    ) -> int:
        """Execute a reservation DELETE with bounded retries for transient SQLite locks."""
        deadline = time.monotonic() + self.sqlite_release_timeout_s
        last_busy_error: sqlite3.OperationalError | None = None

        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if last_busy_error is not None:
                    raise last_busy_error
                raise TimeoutError("expiration du nettoyage des réservations SQLite")

            busy_timeout = min(self.sqlite_busy_timeout_s, self.poll_interval, remaining)
            conn = self._connect(busy_timeout_s=busy_timeout)
            try:
                cursor = conn.execute(statement, parameters)
                return cursor.rowcount
            except sqlite3.OperationalError as error:
                if not _is_sqlite_busy(error):
                    raise
                last_busy_error = error
            finally:
                conn.close()

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                if last_busy_error is not None:
                    raise last_busy_error
                raise TimeoutError("expiration du nettoyage des réservations SQLite")
            time.sleep(min(self.poll_interval, remaining))

    def _release(self, lease: ResourceLease) -> None:
        if lease._released:
            return
        lease_id = lease._lease_id
        if lease_id is None:
            return
        self._delete_with_busy_retry(
            "DELETE FROM resource_reservation WHERE lease_id = ?",
            (lease_id,),
        )
        lease._released = True

    def release_owner(self, owner_id: str) -> int:
        """Libère les réservations d'un propriétaire après confirmation de sa mort."""
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id doit être une chaîne non vide")
        return self._delete_with_busy_retry(
            "DELETE FROM resource_reservation WHERE owner_id = ?",
            (owner_id,),
        )

    def snapshot(self) -> dict[str, int]:
        conn = self._connect()
        try:
            reserved, active_heavy = conn.execute(
                "SELECT COALESCE(SUM(estimated_bytes), 0), "
                "COALESCE(SUM(heavy), 0) FROM resource_reservation"
            ).fetchone()
        finally:
            conn.close()
        return {
            "available_memory_bytes": self.available_memory_bytes,
            "budget_bytes": self.budget_bytes,
            "reserved_bytes": reserved,
            "remaining_bytes": self.budget_bytes - reserved,
            "active_heavy": active_heavy,
            "max_heavy": self.max_heavy,
        }
