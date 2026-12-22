"""Regression tests for SQLite reservation schema migration."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from benchmarks.s2_executions.resource_governor import SQLiteResourceGovernor


def test_sqlite_migration_rejects_primary_key_collation_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-primary-key-collation.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT COLLATE NOCASE PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('Keep-Me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_index = conn.execute(
        "PRAGMA index_xinfo('sqlite_autoindex_resource_reservation_1')"
    ).fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="collation"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_index = conn.execute(
            "PRAGMA index_xinfo('sqlite_autoindex_resource_reservation_1')"
        ).fetchall()
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_index == before_index  # noqa: S101
    assert rows == [("Keep-Me", 654, 1, "worker")]  # noqa: S101


def test_sqlite_migration_rejects_noncanonical_column_type_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-column-type.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes TEXT NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', '00123', 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="type de colonne non pris en charge"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
        column_types = {
            row[1]: row[2] for row in conn.execute("PRAGMA table_info(resource_reservation)")
        }
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101
    assert column_types["estimated_bytes"] == "TEXT"  # noqa: S101


@pytest.mark.parametrize(
    ("estimated_bytes_definition", "owner_id_definition"),
    [
        ("INTEGER NOT NULL", "TEXT NOT NULL"),
        ("INTEGER", "TEXT"),
    ],
    ids=["owner-id-not-null", "estimated-bytes-nullable"],
)
def test_sqlite_migration_rejects_noncanonical_column_nullability_without_data_loss(
    tmp_path: Path,
    estimated_bytes_definition: str,
    owner_id_definition: str,
) -> None:
    database = tmp_path / "legacy-column-nullability.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        f"estimated_bytes {estimated_bytes_definition} CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        f"owner_id {owner_id_definition})"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 123, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    before_nullability = {
        row[1]: row[3] for row in conn.execute("PRAGMA table_info(resource_reservation)")
    }
    conn.close()

    with pytest.raises(RuntimeError, match="nullabilité"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
        after_nullability = {
            row[1]: row[3] for row in conn.execute("PRAGMA table_info(resource_reservation)")
        }
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101
    assert after_nullability == before_nullability  # noqa: S101


def test_sqlite_migration_ignores_check_text_inside_sql_comments(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-check-comment.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT /* CHECK (estimated_bytes > 0) */)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 456, 1, 'worker')")
    conn.commit()
    conn.close()

    SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
        migrated_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
    finally:
        conn.close()

    assert rows == [("keep-me", 456, 1, "worker")]  # noqa: S101
    assert "CHECK (estimated_bytes >= 0)" in migrated_sql  # noqa: S101
    assert "CHECK (heavy IN (0, 1))" in migrated_sql  # noqa: S101


def test_sqlite_migration_rejects_primary_key_replace_conflict_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-primary-key-replace-conflict.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY ON CONFLICT REPLACE, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="conflit"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_migration_rejects_foreign_key_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-foreign-key.db"
    conn = sqlite3.connect(database)
    conn.execute("CREATE TABLE resource_owner (owner_id TEXT PRIMARY KEY)")
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT REFERENCES resource_owner(owner_id))"
    )
    conn.execute("INSERT INTO resource_owner VALUES ('worker')")
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_foreign_keys = conn.execute("PRAGMA foreign_key_list(resource_reservation)").fetchall()
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="clé étrangère"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_foreign_keys = conn.execute(
            "PRAGMA foreign_key_list(resource_reservation)"
        ).fetchall()
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_foreign_keys == before_foreign_keys  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


@pytest.mark.parametrize(
    ("table_options", "expected_error"),
    [
        ("STRICT", "STRICT"),
        ("WITHOUT ROWID", "WITHOUT ROWID"),
    ],
    ids=["strict-table", "without-rowid-table"],
)
def test_sqlite_migration_rejects_unpreserved_table_options_without_data_loss(
    tmp_path: Path,
    table_options: str,
    expected_error: str,
) -> None:
    database = tmp_path / "legacy-table-options.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        f"owner_id TEXT) {table_options}"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_table_options = conn.execute("PRAGMA table_list(resource_reservation)").fetchall()
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match=expected_error):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_table_options = conn.execute("PRAGMA table_list(resource_reservation)").fetchall()
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_table_options == before_table_options  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_migration_rejects_primary_key_sort_order_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-primary-key-sort-order.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY DESC, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    conn.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    conn.commit()
    before_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_index = conn.execute(
        "PRAGMA index_xinfo('sqlite_autoindex_resource_reservation_1')"
    ).fetchall()
    before_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    conn.close()

    with pytest.raises(RuntimeError, match="ordre de clé primaire"):
        SQLiteResourceGovernor(database, 10_000)

    conn = sqlite3.connect(database)
    try:
        after_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_index = conn.execute(
            "PRAGMA index_xinfo('sqlite_autoindex_resource_reservation_1')"
        ).fetchall()
        after_rows = conn.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        conn.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_index == before_index  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_migration_detects_trigger_created_after_schema_preflight(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "legacy-concurrent-trigger.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.commit()
    before_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    original_connect = sqlite3.connect
    trigger_injected = False

    class TriggerInjectionConnection(sqlite3.Connection):
        def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
            nonlocal trigger_injected
            if sql.strip().upper() == "BEGIN IMMEDIATE" and not trigger_injected:
                competing = original_connect(database)
                try:
                    competing.execute(
                        "CREATE TRIGGER preserve_audit AFTER DELETE ON resource_reservation "
                        "BEGIN SELECT 1; END"
                    )
                    competing.commit()
                    trigger_injected = True
                finally:
                    competing.close()
            return super().execute(sql, parameters)

    def connect_with_injection(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        kwargs["factory"] = TriggerInjectionConnection
        return original_connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect_with_injection)

    with pytest.raises(RuntimeError, match="trigger personnalisé"):
        SQLiteResourceGovernor(database, 10_000)

    assert trigger_injected  # noqa: S101

    verify = original_connect(database)
    try:
        after_sql = verify.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verify.execute("SELECT * FROM resource_reservation").fetchall()
        trigger_sql = verify.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='preserve_audit'"
        ).fetchone()[0]
        temporary_table = verify.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation_v2'"
        ).fetchone()
    finally:
        verify.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101
    assert trigger_sql is not None  # noqa: S101
    assert temporary_table is None  # noqa: S101


def test_sqlite_current_schema_rejects_custom_trigger_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "current-schema-custom-trigger.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.execute(
        "CREATE TRIGGER mutate_reservation AFTER INSERT ON resource_reservation "
        "BEGIN UPDATE resource_reservation SET estimated_bytes = estimated_bytes + 100 "
        "WHERE lease_id = NEW.lease_id; END"
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_trigger = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='mutate_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="trigger personnalisé"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_trigger = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='trigger' AND name='mutate_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    actual_state = (after_schema, after_trigger, after_rows)
    expected_state = (before_schema, before_trigger, before_rows)
    if actual_state != expected_state:
        raise AssertionError


def test_sqlite_current_schema_rejects_missing_nonnegative_check_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "current-schema-missing-check.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL, "
        "heavy INTEGER NOT NULL, "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('negative-lease', -500, 0, 'worker')")
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="schéma resource_reservation"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_current_schema_rejects_non_integer_memory_column_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "current-schema-text-memory-column.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes TEXT NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', '500', 0, 'worker')")
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="type de colonne non pris en charge"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


@pytest.mark.parametrize("collation", ['"NOCASE"', "`NOCASE`", "[NOCASE]", "'NOCASE'", "Ω"])
def test_sqlite_migration_rejects_nondefault_owner_collation_without_data_loss(
    tmp_path: Path, collation: str
) -> None:
    database = tmp_path / "legacy-owner-collation.db"
    setup = sqlite3.connect(database)
    setup.create_collation("Ω", lambda left, right: (left > right) - (left < right))
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        f"owner_id TEXT COLLATE {collation})"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 500, 0, 'Worker-A')")
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="collation"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


@pytest.mark.parametrize("estimated_bytes", ["not-an-integer", 1.5])
def test_sqlite_current_schema_rejects_invalid_storage_class_without_data_loss(
    tmp_path: Path, estimated_bytes: object
) -> None:
    database = tmp_path / "invalid-storage-class.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute(
        "INSERT INTO resource_reservation VALUES (?, ?, ?, ?)",
        ("keep-me", estimated_bytes, 1, "worker"),
    )
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="types de stockage des réservations invalides"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_concurrent_initialization_adds_owner_id_once(tmp_path: Path) -> None:
    database = tmp_path / "concurrent-owner-id-initialization.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)))"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('existing-lease', 256, 1)")
    setup.commit()
    setup.close()

    start = Barrier(2)

    def initialize() -> SQLiteResourceGovernor:
        start.wait(timeout=5)
        return SQLiteResourceGovernor(database, 10_000)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(initialize) for _ in range(2)]
        for future in futures:
            future.result(timeout=15)

    verification = sqlite3.connect(database)
    try:
        columns = [
            row[1] for row in verification.execute("PRAGMA table_info(resource_reservation)")
        ]
        rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert columns.count("owner_id") == 1  # noqa: S101
    assert rows == [("existing-lease", 256, 1, None)]  # noqa: S101


@pytest.mark.parametrize(
    "foreign_keys_enabled",
    [False, True],
    ids=["foreign-keys-off", "foreign-keys-on"],
)
def test_sqlite_migration_rejects_inbound_foreign_key_without_data_loss(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    foreign_keys_enabled: bool,
) -> None:
    database = tmp_path / "legacy-inbound-foreign-key.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute(
        "CREATE TABLE audit_ref ("
        "lease_id TEXT REFERENCES resource_reservation(lease_id) ON DELETE CASCADE)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.execute("INSERT INTO audit_ref VALUES ('keep-me')")
    setup.commit()
    before_reservation_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_child_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='audit_ref'"
    ).fetchone()[0]
    before_child_fk = setup.execute("PRAGMA foreign_key_list(audit_ref)").fetchall()
    setup.close()

    original_connect = SQLiteResourceGovernor._connect

    def connect_with_foreign_key_setting(
        governor: SQLiteResourceGovernor, *, busy_timeout_s: float | None = None
    ) -> sqlite3.Connection:
        connection = original_connect(governor, busy_timeout_s=busy_timeout_s)
        connection.execute(f"PRAGMA foreign_keys = {int(foreign_keys_enabled)}")
        return connection

    monkeypatch.setattr(SQLiteResourceGovernor, "_connect", connect_with_foreign_key_setting)

    with pytest.raises(RuntimeError, match="clé étrangère entrante"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        reservation_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        child_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='audit_ref'"
        ).fetchone()[0]
        child_fk = verification.execute("PRAGMA foreign_key_list(audit_ref)").fetchall()
        reservation_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
        child_rows = verification.execute("SELECT * FROM audit_ref").fetchall()
    finally:
        verification.close()

    assert reservation_sql == before_reservation_sql  # noqa: S101
    assert child_sql == before_child_sql  # noqa: S101
    assert child_fk == before_child_fk  # noqa: S101
    assert reservation_rows == [("keep-me", 654, 1, "worker")]  # noqa: S101
    assert child_rows == [("keep-me",)]  # noqa: S101


@pytest.mark.parametrize(
    "dependency_kind",
    ["view", "trigger"],
    ids=["dependent-view", "external-trigger"],
)
def test_sqlite_migration_rejects_external_sql_dependency_without_data_loss(
    tmp_path: Path,
    dependency_kind: str,
) -> None:
    database = tmp_path / f"legacy-external-{dependency_kind}.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    if dependency_kind == "view":
        setup.execute(
            "CREATE VIEW reservation_view AS "
            "SELECT lease_id, estimated_bytes FROM resource_reservation"
        )
        dependency_name = "reservation_view"
        dependency_type = "view"
    else:
        setup.execute("CREATE TABLE audit_log (event_id INTEGER PRIMARY KEY)")
        setup.execute(
            "CREATE TRIGGER audit_add AFTER INSERT ON audit_log "
            "BEGIN INSERT INTO resource_reservation "
            "VALUES ('from-trigger', 1, 0, NULL); END"
        )
        dependency_name = "audit_add"
        dependency_type = "trigger"
    setup.commit()
    before_table_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    before_dependency_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type=? AND name=?",
        (dependency_type, dependency_name),
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="dépendance externe"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_table_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
        after_dependency_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type=? AND name=?",
            (dependency_type, dependency_name),
        ).fetchone()[0]
    finally:
        verification.close()

    assert after_table_sql == before_table_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101
    assert after_dependency_sql == before_dependency_sql  # noqa: S101


def test_sqlite_migration_allows_unrelated_views_and_triggers(tmp_path: Path) -> None:
    database = tmp_path / "legacy-unrelated-sql-objects.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.execute("CREATE TABLE audit_log (event_id INTEGER PRIMARY KEY)")
    setup.execute("CREATE TABLE audit_copy (event_id INTEGER)")
    setup.execute("CREATE VIEW audit_view AS SELECT event_id FROM audit_log")
    setup.execute(
        "CREATE TRIGGER audit_copy_insert AFTER INSERT ON audit_log "
        "BEGIN INSERT INTO audit_copy VALUES (NEW.event_id); END"
    )
    setup.execute("CREATE VIEW audit_write_view AS SELECT event_id FROM audit_log")
    setup.execute(
        "CREATE TRIGGER audit_view_insert INSTEAD OF INSERT ON audit_write_view "
        "BEGIN INSERT INTO audit_log VALUES (NEW.event_id); END"
    )
    setup.commit()
    setup.close()

    SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        rows = verification.execute(
            "SELECT * FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
        view_exists = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='view' AND name='audit_view'"
        ).fetchone()
        trigger_exists = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='audit_copy_insert'"
        ).fetchone()
        view_trigger_exists = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='audit_view_insert'"
        ).fetchone()
    finally:
        verification.close()

    assert rows == [("keep-me", 654, 1, "worker")]  # noqa: S101
    assert view_exists is not None  # noqa: S101
    assert trigger_exists is not None  # noqa: S101
    assert view_trigger_exists is not None  # noqa: S101


@pytest.mark.parametrize(
    "conflict_policy",
    ["ROLLBACK", "ABORT", "FAIL", "IGNORE", "REPLACE"],
)
def test_sqlite_migration_rejects_not_null_conflict_policy_without_data_loss(
    tmp_path: Path,
    conflict_policy: str,
) -> None:
    database = tmp_path / f"legacy-not-null-conflict-{conflict_policy.lower()}.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        f"estimated_bytes INTEGER NOT NULL ON CONFLICT {conflict_policy} "
        "CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.commit()
    before_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="politique de conflit NOT NULL"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_migration_preserves_multiple_rows_without_legacy_owner_id(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-multiple-rows-without-owner.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)))"
    )
    expected_rows = [
        ("lease-a", 128, 0, None),
        ("lease-b", 4096, 1, None),
        ("lease-c", 2048, 0, None),
    ]
    setup.executemany(
        "INSERT INTO resource_reservation (lease_id, estimated_bytes, heavy) VALUES (?, ?, ?)",
        [row[:3] for row in expected_rows],
    )
    setup.commit()
    setup.close()

    # 6,272 octets sont conservés : choisir un budget supérieur sans modifier les lignes.
    SQLiteResourceGovernor(database, 12_000)

    verification = sqlite3.connect(database)
    try:
        migrated_rows = verification.execute(
            "SELECT lease_id, estimated_bytes, heavy, owner_id "
            "FROM resource_reservation ORDER BY lease_id"
        ).fetchall()
        temporary_table = verification.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='resource_reservation_v2'"
        ).fetchone()
    finally:
        verification.close()

    assert migrated_rows == expected_rows  # noqa: S101
    assert temporary_table is None  # noqa: S101


def test_sqlite_migration_parser_handles_escaped_quotes_and_parentheses_in_check_literals(
    tmp_path: Path,
) -> None:
    database = tmp_path / "legacy-escaped-check-literal.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1) AND lease_id != 'x''(y)'), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.commit()
    before_sql = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    before_rows = setup.execute("SELECT * FROM resource_reservation").fetchall()
    setup.close()

    with pytest.raises(RuntimeError, match="contrainte CHECK personnalisée"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_sql = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        after_rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert after_sql == before_sql  # noqa: S101
    assert after_rows == before_rows  # noqa: S101


def test_sqlite_current_schema_upgrades_nullable_lease_id_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "current-schema-nullable-lease-id.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes >= 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 100, 0, NULL)")
    setup.commit()
    setup.close()

    SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        lease_id_info = next(
            row
            for row in verification.execute("PRAGMA table_info(resource_reservation)")
            if row[1] == "lease_id"
        )
        rows = verification.execute("SELECT * FROM resource_reservation").fetchall()
    finally:
        verification.close()

    assert lease_id_info[3] == 1  # noqa: S101
    assert rows == [("keep-me", 100, 0, None)]  # noqa: S101


def test_migration_refuses_preexisting_legacy_temp_table_without_data_loss(
    tmp_path: Path,
) -> None:
    database = tmp_path / "migration-existing-legacy-temp-table.db"
    setup = sqlite3.connect(database)
    setup.execute(
        "CREATE TABLE resource_reservation ("
        "lease_id TEXT PRIMARY KEY, "
        "estimated_bytes INTEGER NOT NULL CHECK (estimated_bytes > 0), "
        "heavy INTEGER NOT NULL CHECK (heavy IN (0, 1)), "
        "owner_id TEXT)"
    )
    setup.execute("INSERT INTO resource_reservation VALUES ('keep-me', 654, 1, 'worker')")
    setup.execute("CREATE TABLE resource_reservation_next (marker TEXT NOT NULL)")
    setup.execute("INSERT INTO resource_reservation_next VALUES ('preserve-temp')")
    setup.commit()
    before_schema = setup.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
    ).fetchone()[0]
    setup.close()

    with pytest.raises(RuntimeError, match="resource_reservation_next"):
        SQLiteResourceGovernor(database, 10_000)

    verification = sqlite3.connect(database)
    try:
        after_schema = verification.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='resource_reservation'"
        ).fetchone()[0]
        reservations = verification.execute("SELECT * FROM resource_reservation").fetchall()
        temp_schema = verification.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type='table' AND name='resource_reservation_next'"
        ).fetchone()[0]
        temp_rows = verification.execute(
            "SELECT * FROM resource_reservation_next"
        ).fetchall()
    finally:
        verification.close()

    assert after_schema == before_schema  # noqa: S101
    assert reservations == [("keep-me", 654, 1, "worker")]  # noqa: S101
    assert temp_schema == "CREATE TABLE resource_reservation_next (marker TEXT NOT NULL)"  # noqa: S101
    assert temp_rows == [("preserve-temp",)]  # noqa: S101
