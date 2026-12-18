"""Regression tests for SQLite reservation schema migration."""

import sqlite3
from pathlib import Path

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
